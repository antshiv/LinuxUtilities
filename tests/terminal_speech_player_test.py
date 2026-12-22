import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_summary_inbox as inbox
from terminal_speech_player import waveform


class TerminalSpeechTest(unittest.TestCase):
    def test_waveform_bins_include_end_and_negative_peaks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 24000, 0, "NONE", ""))
                wav.writeframes(struct.pack("<5h", 0, 0, 0, 0, -32768))
            self.assertEqual(waveform(path, 3), "007")
            self.assertEqual(waveform(path, 80), "00007")

    def test_default_pronunciations_use_whole_terms_once(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            path = Path(tmp) / "linuxutilities/pronunciations.json"
            src = "CKE ASR, CKE, XCKE, CKE2."
            self.assertEqual(inbox.pronounce(src, None), src)
            path.parent.mkdir()
            path.write_text(json.dumps({"CKE ASR": "voice", "CKE": "C K E", "voice": "nested"}))
            self.assertEqual(inbox.pronounce(src, None), "voice, C K E, XCKE, CKE2.")
            path.write_text('{"CKE": null}')
            with self.assertRaises(ValueError):
                inbox.pronounce(src, None)

    def test_only_a_change_in_spoken_text_invalidates_cached_audio(self):
        import agent_reply_ledger as ledger
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_STATE_HOME": tmp}):
            target = ("window", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073", "Window 1", "Shell 1")
            record = ledger.new_request(target)
            ledger.register_request(record)
            path = Path(record["summary_path"])
            path.write_text(f"Request ID: {record['id']}\nStatus: complete\n\nCKE is ready.\n")
            completed = ledger.completed_summary(record)
            dictionary = Path(tmp) / "pronunciations.json"
            dictionary.write_text("{}")
            spoken = []
            def render(text, output, title):
                spoken.append(text.read_text().strip())
                page = output / f"sample-{len(spoken)}.reader.html"
                page.touch()
                inbox.reader_audio(page).touch()
                return page, 1
            def build():
                current = ledger.load_ledger()["requests"][-1]
                return inbox.build_or_reuse_reader(current, completed, dictionary)[1]
            with patch.object(inbox, "make_reader", side_effect=render):
                self.assertTrue(build())
                dictionary.write_text('{"CKE":"C K E"}')
                self.assertTrue(build())
                dictionary.write_text('{"CKE":"C K E","ASR":"A S R"}')
                self.assertFalse(build())
            self.assertEqual(spoken, ["CKE is ready.", "C K E is ready."])
            self.assertEqual(ledger.completed_summary(record), completed)
