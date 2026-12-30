"""Local Whisper scheduling and transport, without a mic or model downloads."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_live as live
import voice_warm as warm


def write(path, samples):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, live.RATE, 0, 'NONE', ''))
        out.writeframes(samples)


def result(word):
    return {}, dict(transcript_text=word, stop="eos")


class WarmTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.audio = self.work/"clip.wav"
        self.pcm = b"\x00\x08"*live.RATE

    def test_overlapping_drafts_revise_only_the_tail(self):
        self.assertEqual(live.draft_tail("first two words then a draft", "Words, then a correction"),
                         "first two Words, then a correction")

    def test_drafts_continue_after_limit_and_ignore_sparse_hypotheses(self):
        write(self.audio, self.pcm*10)
        preview = self.work/"preview.json"
        calls = []
        def decode(path):
            calls.append(path)
            if len(calls) == 1:
                write(self.audio, self.pcm*28)
                return result("these words should stay")
            if len(calls) == 2:
                write(self.audio, self.pcm*34)
                return result("oops")
            self.assertEqual(json.loads(preview.read_text())["text"], "these words should stay")
            return result("should stay through the end")
        self.assertIsNone(live.full_recording(self.audio, self.work, decode, lambda: len(calls) == 3))
        draft = json.loads(preview.read_text())
        self.assertEqual(draft["through"], 34)
        self.assertEqual(draft["text"], "these words should stay through the end")
        self.assertFalse(draft["stable"])
        self.assertFalse((self.work/"complete.json").exists())

    def test_short_final_redecodes_all_samples_independently(self):
        write(self.audio, self.pcm*18)
        sizes = []
        def decode(path):
            with wave.open(str(path)) as sample:
                sizes.append(sample.getnframes())
            return result("partial" if len(sizes) == 1 else "final " * 18)
        report = live.full_recording(self.audio, self.work, decode, lambda: bool(sizes))
        self.assertLess(sizes[0], sizes[1])
        self.assertEqual(sizes[1], 18*live.RATE)
        self.assertEqual(report["decoder"]["transcript_text"].split(), ["final"]*18)

    def test_first_draft_is_early_and_local_only(self):
        samples = self.pcm + self.pcm[:live.RATE//2]
        self.assertEqual(live.boundary(samples, False, 0), (0, False))
        self.assertEqual(live.boundary(samples, False, 0, recover=True),
                         (len(samples)//2, False))

    def test_exact_draft_reuse_and_changed_audio(self):
        for change in (False, True):
            calls = []
            write(self.audio, self.pcm*2)
            def decode(path):
                calls.append(path)
                if change:
                    write(self.audio, self.pcm*2 + b"\x01\x00")
                return result(str(len(calls)))
            report = live.stream(self.audio, self.work, decode, lambda: bool(calls), recover=True)
            self.assertEqual(len(calls), 2 if change else 1)
            self.assertEqual(report['decoder']['transcript_text'], str(len(calls)))

    def test_rolling_draft_never_replaces_full_audio(self):
        write(self.audio, self.pcm*8)
        seen = []
        def decode(path):
            with wave.open(str(path)) as clip:
                seen.append(clip.getnframes())
            return result("draft" if len(seen)==1 else "full")
        report = live.stream(self.audio, self.work, decode, lambda: bool(seen), recover=True)
        self.assertEqual(seen, [live.RATE*5, live.RATE*8])
        self.assertEqual(report['decoder']['transcript_text'], "full")

    def test_failed_warm_socket_retries_same_clip(self):
        write(self.audio, self.pcm)
        left, right = socket.socketpair()
        right.close()
        @contextmanager
        def isolated(*_):
            yield lambda path: result(path.name)
        with patch.object(warm, 'connect', return_value=left), patch.object(warm, 'engine', isolated):
            with warm.decoder(self.work, self.work, self.work) as decode:
                self.assertEqual(decode(self.audio), result(self.audio.name))
                self.assertEqual(decode(self.audio), result(self.audio.name))

    def test_resident_pair_is_reused_cleans_files_and_expires(self):
        endpoint = str(self.work/'test.sock')
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(endpoint)
        listener.listen(1)
        loaded = []
        @contextmanager
        def engine(*_):
            loaded.append(True)
            def decode(path, scratch):
                (scratch/'report.json').write_text('private')
                with wave.open(str(path)) as clip:
                    return result(str(clip.getnframes()))
            yield decode
        with patch.object(warm,'engine',engine), patch.object(warm,'IDLE_SECONDS',.5):
            server = threading.Thread(target=warm.serve, args=(listener,self.work,self.work),daemon=True)
            server.start()
            for n in (1,2):
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(2)
                    sock.connect(endpoint)
                    self.assertEqual(sock.recv(1),b"R")
                    pcm = self.pcm*n
                    sock.sendall(len(pcm).to_bytes(4,"big")+pcm)
                    size = int.from_bytes(warm.receive(sock,4),"big")
                    self.assertEqual(json.loads(warm.receive(sock,size))[1]["transcript_text"],str(n*live.RATE))
                    self.assertEqual(list(self.work.rglob('*.json')),[])
                    self.assertEqual(list(self.work.rglob('*.wav')),[])
            server.join(3)
            self.assertFalse(server.is_alive())
            self.assertEqual(loaded,[True])

    def test_public_socket_directory_is_rejected(self):
        (self.work/'linuxutilities-asr').mkdir()
        (self.work/'linuxutilities-asr').chmod(0o755)
        with patch.dict(os.environ,XDG_RUNTIME_DIR=str(self.work)):
            with self.assertRaises(PermissionError):
                warm.address(self.work,self.work)

    def test_stopping_takes_priority_over_draft(self):
        write(self.audio, self.pcm*8)
        signals = iter([False, True, True])
        lengths = []
        def decode(path):
            with wave.open(str(path)) as f:
                lengths.append(f.getnframes())
            return result('full')
        live.stream(self.audio, self.work, decode, lambda:next(signals), recover=True)
        self.assertEqual(lengths, [8*live.RATE])

    def test_exact_match_does_not_skip_eos_check(self):
        write(self.audio, self.pcm*2)
        seen = []
        def decode(path):
            seen.append(path)
            return {}, dict(transcript_text='truncated',stop='limit')
        with self.assertRaisesRegex(ValueError, 'Uncertain segment'):
            live.stream(self.audio, self.work, decode, lambda:bool(seen), recover=True)
        self.assertEqual(len(seen), 1)

    def test_opt_out_avoids_socket(self):
        @contextmanager
        def isolated(*_):
            yield lambda path:result('isolated')
        with patch.dict(os.environ, VOICE_KEEP_WARM='0'), patch.object(warm,'connect') as connect, \
                patch.object(warm,'engine', isolated):
            with warm.decoder(self.work,self.work,self.work) as decode:
                self.assertEqual(decode(self.audio),result('isolated'))
            connect.assert_not_called()

    def test_replaced_weights_invalidate_cache(self):
        for role in ('encoder','decoder'):
            folder = self.work/role
            folder.mkdir()
            for filename in ('config.json','weights.bump','libmodel.so','libckernel_engine.so'):
                (folder/filename).touch()
        scripts = self.work/'version/v8/scripts'
        scripts.mkdir(parents=True)
        (scripts/'run_whisper_v8.py').touch()
        with patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.work)):
            first = warm.address(self.work,self.work)
            (self.work/'decoder/weights.bump').write_bytes(b'new')
            self.assertNotEqual(first, warm.address(self.work,self.work))
