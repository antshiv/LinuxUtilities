"""Contract tests for the offline voice-summary reader."""

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import wave


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/summary_script_player.py"
SPEC = importlib.util.spec_from_file_location("summary_script_player", SCRIPT)
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


class SummaryScriptPlayerTest(unittest.TestCase):
    def fixture(self, root: Path, source: str = "Hello world"):
        audio = root / "spoken.wav"
        with wave.open(str(audio), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)
            wav.writeframes(b"\0\0" * 24000)
        digest = hashlib.sha256(source.encode()).hexdigest()
        events = root / "events.ndjson"
        rows = [
            {"type": "started", "id": "request-1"},
            {"type": "chunk", "id": "request-1", "index": 0,
             "source_sha256": digest, "source_start": 0, "source_end": 6,
             "source_text": "Hello", "audio_start_sample": 0,
             "audio_end_sample": 12000, "samples": 12000},
            {"type": "chunk", "id": "request-1", "index": 1,
             "source_sha256": digest, "source_start": 6, "source_end": len(source),
             "source_text": source[6:], "audio_start_sample": 12000,
             "audio_end_sample": 24000, "samples": 12000},
            {"type": "complete", "id": "request-1", "total_chunks": 2,
             "source_sha256": digest, "samples": 24000},
        ]
        events.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        return events, audio, rows

    def test_exact_source_and_audio_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            events, audio, _ = self.fixture(Path(temporary))
            cues = reader.checked_cues("Hello world\n", events, audio)
            self.assertEqual(cues, [
                {"start": 0, "end": .5, "from": 0, "to": 6},
                {"start": .5, "end": 1, "from": 6, "to": 11},
            ])

    def test_rejects_changed_text_and_missing_chunk(self):
        with tempfile.TemporaryDirectory() as temporary:
            events, audio, rows = self.fixture(Path(temporary))
            with self.assertRaisesRegex(ValueError, "hash"):
                reader.checked_cues("Different text", events, audio)
            events.write_text("\n".join(json.dumps(row) for row in
                                         [rows[0], rows[1], rows[3]]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "chunk count"):
                reader.checked_cues("Hello world", events, audio)

    def test_rejects_audio_duration_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            events, audio, _ = self.fixture(Path(temporary))
            with wave.open(str(audio), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(24000)
                wav.writeframes(b"\0\0" * 12000)
            with self.assertRaisesRegex(ValueError, "duration"):
                reader.checked_cues("Hello world", events, audio)

    def test_embedded_text_cannot_close_script_element(self):
        html = reader.render("</script><script>alert(1)</script>", [],
                             'audio".wav', "<unsafe>")
        self.assertIn("\\u003c/script\\u003e", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("audio%22.wav", html)


if __name__ == "__main__":
    unittest.main()
