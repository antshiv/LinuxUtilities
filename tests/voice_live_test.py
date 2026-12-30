"""Live transcription must preserve the original recording and final review."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import voice_ryzen as ryzen
import voice_live as live
import voice_note as note

def sound(seconds):
    return b"\x00\x08" * int(seconds * live.RATE)

def wav(path, pcm):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, live.RATE, 0, "NONE", ""))
        f.writeframes(pcm)


class LiveTest(unittest.TestCase):
    def test_zero_length_header_before_recorder_closes(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory)/"audio.wav"
            wav(p, b"")
            with p.open("ab") as f:
                f.write(sound(6))
            self.assertEqual(live.read_pcm(p, live.RATE, False), sound(5))

    def test_only_pause_commits_before_stop(self):
        self.assertEqual(live.boundary(sound(4), False, 0), (4*live.RATE, False))
        self.assertEqual(live.boundary(sound(5), False, 4*live.RATE), (0, False))
        self.assertEqual(live.boundary(bytes(8*live.RATE), False, 0), (0, False))
        with self.assertRaises(ValueError):
            live.boundary(sound(28), False, 0)

    @patch.dict("os.environ", VOICE_RELATIVE_PAUSES="")
    def test_noisy_window_defers_to_timestamp_decode_even_with_fast_drafts(self):
        import numpy as np
        samples = np.full(live.LIMIT, 11000, dtype="<i2")
        samples[15*live.RATE:16*live.RATE] = 900
        for stopped in (True, False):
            with self.assertRaisesRegex(ValueError, "No safe speech boundary"):
                live.boundary(samples.tobytes(), stopped, live.RATE, recover=True)

    @patch.dict("os.environ", VOICE_RELATIVE_PAUSES="1")
    def test_loud_pause_recovery_is_opt_in_and_preserves_all_audio(self):
        import numpy as np
        # Background RMS 900 exceeds the legacy absolute ceiling.
        samples = np.full(30 * live.RATE, 11000, dtype="<i2")
        samples[15*live.RATE:16*live.RATE] = 900
        pcm = samples.tobytes()
        with self.assertRaisesRegex(ValueError, "No safe speech boundary"):
            live.boundary(pcm[:2*live.LIMIT], False, 0)
        with self.assertRaisesRegex(ValueError, "No safe speech boundary"):
            live.boundary(sound(28), False, 0, recover=True)
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            audio = work/"input.wav"
            wav(audio, pcm)
            seen = []
            # Even a clean EOS can omit the beginning of a noisy segment.
            with self.assertRaisesRegex(ValueError, "Sparse local transcript"):
                live.stream(audio, work, lambda _: ({}, dict(
                    transcript_text="word " * 15, stop="eos")), lambda: True, recover=True)
            def decode(path):
                with wave.open(str(path)) as w:
                    seen.append(w.readframes(w.getnframes()))
                return {}, dict(transcript_text="word " * 24, stop="eos")
            result = live.stream(audio, work, decode, lambda: True, recover=True)
            self.assertEqual(len(seen), 2)
            self.assertEqual(b"".join(seen), pcm)
            self.assertEqual(result["source_frames"], len(samples))

    def test_premature_eos_cannot_deliver_sparse_local_text(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            audio = work/"input.wav"
            wav(audio, sound(24))
            with self.assertRaisesRegex(ValueError, "Sparse local transcript"):
                live.stream(audio, work, lambda _: ({}, dict(
                    transcript_text="only three words", stop="eos")), lambda: True, recover=True)
            self.assertFalse((work/"complete.json").exists())

    def test_worker_failure_only_reports_known_categories(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            session = Mock(process=Mock(returncode=1), work=work)
            for reason, expected in (("no_safe_boundary", "no_safe_boundary"),
                                     ("sensitive details", "worker_exit_1")):
                (work/"failure.txt").write_text(reason)
                self.assertIsNone(live.LiveNote.finish(session, work/"report.json"))
                self.assertEqual(session.failure_reason, expected)
                self.assertFalse((work/"report.json").exists())

    def test_no_partial_text_or_lost_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            audio = work/"audio.wav"
            pcm = sound(14) + bytes(live.RATE) + sound(5)
            wav(audio, sound(5))
            seen = []
            def decode(sample):
                with wave.open(str(sample)) as f:
                    seen.append(f.readframes(f.getnframes()))
                if len(seen)==1:
                    wav(audio, pcm)
                return {}, {"transcript_text": ["draft", "first", "second"][len(seen)-1], "stop":"eos"}
            result = live.stream(audio, work, decode, lambda:len(seen)==2)
            self.assertEqual(result["decoder"]["transcript_text"], "first second")
            self.assertEqual(b''.join(seen[1:]), pcm)
            self.assertEqual(result["source_frames"], len(pcm)//2)

    def test_never_commit_truncated_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            audio = work/"audio.wav"
            wav(audio, sound(1))
            with self.assertRaises(ValueError):
                live.stream(audio,work,lambda f:({},dict(transcript_text="partial",stop="limit")),lambda:True)

    def test_menu_invalid_key_never_starts_capture(self):
        with patch("builtins.input", side_effect=["x", "P", ""]), patch("builtins.print"):
            self.assertEqual(note.choose_voice(False), "")

    def test_color_is_optional(self):
        with patch.object(sys.stdout, "isatty", return_value=True), patch.dict("os.environ", {"TERM":"xterm"}, clear=True):
            self.assertIn("\033[", note.tone("REC"))
            with patch.dict("os.environ", NO_COLOR="1"):
                self.assertEqual(note.tone("REC"), "REC")

    def test_fast_draft_never_commits(self):
        self.assertEqual(live.boundary(sound(2), False, 0, True), (2*live.RATE, False))
        self.assertEqual(live.boundary(sound(2), False, 0), (0, False))

    def test_remote_coverage_and_model(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(ryzen.subprocess, "check_output") as ssh:
            audio = Path(directory)/"clip.wav"
            wav(audio, sound(2))
            with self.assertRaises(ValueError):
                ryzen.decode(audio, "")
            ssh.assert_not_called()
            ssh.return_value = b'{"status":"pass","frames":31999,"text":"bad"}'
            with self.assertRaises(ValueError):
                ryzen.decode(audio, "p")
            ssh.return_value = b'{"status":"pass","frames":32000,"text":"good"}'
            for key, name in ryzen.MODELS.items():
                enc, dec = ryzen.decode(audio, key)
                self.assertEqual(enc["model"], name)
                self.assertEqual(dec["transcript_text"], "good")
                self.assertIn("ryzen", ssh.call_args.args[0])
                self.assertEqual(ssh.call_args.kwargs["input"], audio.read_bytes())

    def test_pane_uses_only_completed_text_or_full_fallback(self):
        for mode, expected in [("live","complete"),("failed","batch"),("batch","batch"),("m","complete"),("c","complete"),("p","complete")]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                def complete(report):
                    if mode=="failed":
                        return None
                    report.write_text(json.dumps({"decoder":{"transcript_text":"complete"}}))
                    return "complete"
                def fallback(audio,report,*args,**kwargs):
                    report.write_text(json.dumps({"decoder":{"transcript_text":"batch"}}))
                    return "batch"
                worker = Mock(failure_reason="timeout" if mode=="failed" else None)
                worker.finish.side_effect = complete
                worker.line.return_value = "draft"
                with patch.object(sys,'argv',['voice_note','--out-dir',directory,'--pane-id','test']), \
                     patch.object(sys.stdin,'isatty',return_value=True), \
                     patch('builtins.input',return_value="b" if mode=="batch" else mode.upper() if mode in ryzen.MODELS else ""), \
                     patch.dict('os.environ',VOICE_LIVE="1", VOICE_RYZEN="1"), \
                     patch.object(note,'record_audio') as record, \
                     patch.object(note,'LiveNote',return_value=worker) as start, \
                     patch.object(note,'transcribe',side_effect=fallback) as batch, \
                     patch.object(note,'send_to_shell') as send:
                    self.assertEqual(note.main(),0)
                    self.assertEqual(start.called, mode!="batch")
                    self.assertEqual(worker.close.called, mode!="batch")
                    self.assertEqual(batch.called, mode in ("failed", "batch"))
                    if start.called:
                        self.assertEqual(start.call_args.args[3], mode if mode in ryzen.MODELS else "")
                    self.assertEqual(send.call_count,1)
                    self.assertEqual(send.call_args.args[0],expected)
                    self.assertEqual(record.call_args.kwargs["preview"] is None, mode=="batch")

if __name__ == "__main__":
    unittest.main()
