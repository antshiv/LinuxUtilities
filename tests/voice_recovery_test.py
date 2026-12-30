import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_agent as agent
import voice_live as live


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root / "speech.wav"
        self.report = self.root / "whisper.json"
        with wave.open(str(self.audio), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(b"\x00\x01"*16000 + b"\x02\x00"*32000 + b"\x01\x01"*16000)
        self.segments = [dict(source_frame_start=a, source_frame_consumed_end=b,
                              decoder=dict(transcript_text=t, stop=stop))
                         for a, b, t, stop in [(0, 16000, "start", "eos"),
                            (16000, 48000, "CK-E, "*48, "max_tokens"),
                            (48000, 64000, "end", "eos")]]

    def test_single_word_after_long_speech_is_rechecked_even_on_eos(self):
        with wave.open(str(self.audio), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(b"\x10\x01"*16000*24)
        data = dict(segments=[dict(source_frame_start=0, source_frame_consumed_end=24*16000,
                                   decoder=dict(transcript_text="the", stop="eos"))])
        bad = Mock(return_value=dict(decoder=dict(transcript_text="the", stop="eos")))
        with self.assertRaises(agent.VoiceError):
            agent.retry_windows(self.audio, self.report, data, bad)
        self.assertFalse(self.report.with_suffix(".retry.json").exists())
        good = Mock(return_value=dict(decoder=dict(transcript_text="one two three four five six seven eight", stop="eos")))
        self.assertEqual(len(agent.retry_windows(self.audio, self.report, data, good).split()), 16)
        self.assertEqual(good.call_count, 2)

    def test_only_bad_interval_retried_without_frame_loss(self):
        frames = []
        def decode(path, _):
            with wave.open(str(path)) as w:
                frames.append(w.readframes(w.getnframes()))
            return dict(decoder=dict(transcript_text="new", stop="eos"))
        text = agent.retry_windows(self.audio, self.report, dict(segments=self.segments), decode)
        self.assertEqual(text, "start new new end")
        self.assertEqual(len(frames), 2)
        self.assertEqual(b"".join(frames), b"\x02\x00"*32000)
        self.assertEqual(json.loads((self.root/"whisper.retry.json").read_text())["transcript_text"], text)

    def test_retry_still_loops_or_truncates(self):
        for stop, text in [("eos", "the server "*12), ("max_tokens", "truncated"), ("eos", "")]:
            with self.assertRaises(agent.VoiceError):
                agent.retry_windows(self.audio, self.report, dict(segments=self.segments),
                                    lambda *_: dict(decoder=dict(transcript_text=text, stop=stop)))
        self.assertFalse((self.root/"whisper.retry.json").exists())

    def test_live_loop_never_becomes_a_message(self):
        session = Mock(process=Mock(returncode=0), work=self.root)
        (self.root/"complete.json").write_text(json.dumps(dict(decoder=dict(transcript_text="CK-E, "*45))))
        self.assertIsNone(live.LiveNote.finish(session, self.report))
        self.assertEqual(session.failure_reason, "repeated_phrase")
        self.assertFalse(self.report.exists())
        self.assertFalse(agent.decoder_loop("CKE, CKE, test it again, again."))
