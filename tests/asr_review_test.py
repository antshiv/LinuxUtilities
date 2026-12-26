import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from asr_benchmark import PUBLIC
from asr_review import register


class References(unittest.TestCase):
    def test_preserve_history_and_dont_overwrite_frozen_reference(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)/"private"
            note = Path(root)/"note"
            note.mkdir()
            (note/"recording.wav").write_bytes((PUBLIC.parent/"calendar.wav").read_bytes())
            (note/"transcript.txt").write_text("old result")
            register(folder, "sample", "checked words", note)
            manifest = folder/"cases.json"
            data = json.loads(manifest.read_text())
            self.assertEqual(data[0]["baseline"], "old result")
            self.assertEqual(data[0]["reference"], "checked words")
            with self.assertRaises(ValueError):
                register(folder, "duplicate", "checked words", note)
            with self.assertRaises(ValueError):
                register(folder, "sample", "replacement")
            del data[0]["reference"]
            manifest.write_text(json.dumps(data))
            register(folder, "sample", "checked words")
            self.assertEqual(json.loads(next(folder.glob("*.bak")).read_text()), data)
            self.assertEqual(json.loads(manifest.read_text())[0]["reference"], "checked words")
