import base64
import hashlib
import io
import os
import shlex
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cke_summary_reader as reader


def response_for(source, request_id, *, corrupt=False):
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\0\0" * 240)
    chunk_audio = audio.getvalue()
    digest = hashlib.sha256(source.encode()).hexdigest()
    rows = [
        {"type": "started", "id": request_id},
        {"type": "chunk", "id": request_id, "index": 0,
         "source_start": 0, "source_end": len(source), "source_text": source,
         "source_sha256": digest, "audio_start_sample": 0,
         "audio_end_sample": 240, "samples": 240,
         "wav_sha256": "wrong" if corrupt else hashlib.sha256(chunk_audio).hexdigest(),
         "wav_base64": base64.b64encode(chunk_audio).decode()},
        {"type": "complete", "id": request_id, "source_sha256": digest,
         "total_chunks": 1, "samples": 240},
    ]
    return ("\n".join(json.dumps(row) for row in rows) + "\n").encode()


class SummaryReaderTest(unittest.TestCase):
    def test_configured_speech_service_receives_text_on_stdin(self):
        with patch.dict(os.environ, {"LINUXUTILS_KOKORO_SSH_HOST": "speech-worker",
                                     "LINUXUTILS_KOKORO_URL": "http://localhost:8112/audio/speech"}), \
             patch.object(reader.subprocess, "run") as run:
            reader.request_speech("Private summary", "request-1")
        args = run.call_args.args[0]
        self.assertEqual(args[-2], "speech-worker")
        self.assertEqual(shlex.split(args[-1])[-1], "http://localhost:8112/audio/speech")
        self.assertEqual(json.loads(run.call_args.kwargs["input"])["text"], "Private summary")
        self.assertNotIn("Private summary", args[-1])

    def test_checked_reader_contains_matching_text_and_audio(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            text_path = folder / "summary.txt"
            text_path.write_text("Hello there.\n")
            with patch.object(reader, "request_speech", side_effect=lambda text, rid: response_for(text, rid)):
                page, cues = reader.make_reader(text_path, folder / "out", "Agent update")
            self.assertEqual(cues, 1)
            self.assertIn("Hello there.", page.read_text())
            self.assertTrue(page.with_name(page.name.replace(".reader.html", ".wav")).is_file())

    def test_corrupt_chunk_is_not_published(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            text_path = folder / "summary.txt"
            text_path.write_text("Hello there.")
            out = folder / "out"
            with patch.object(reader, "request_speech", side_effect=lambda text, rid: response_for(text, rid, corrupt=True)):
                with self.assertRaisesRegex(ValueError, "hash differs"):
                    reader.make_reader(text_path, out, "Agent update")
            self.assertEqual(list(out.glob("*.reader.html")), [])


if __name__ == "__main__":
    unittest.main()
