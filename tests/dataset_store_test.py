"""Offline dataset import, cleaning and sealed handoff checks."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dataset_store as ds


class DatasetTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = patch.object(ds.data, "ROOT", Path(folder.name))
        root.start()
        self.addCleanup(root.stop)

    def test_filter(self):
        rows = ds.parse_file(
            "test.csv",
            b"phrase,label\n Open  my shell ,shell\nopen my shell,shell\nwindow number seven,window\n,xyz\nlaunch foo,nonsense\ncustom tab,tabs\ncustom tab,window\n",
        )
        reviewed = ds.review(ds.mapped(rows, "phrase", "label"))
        self.assertEqual(
            [s for _, s in reviewed],
            [
                "Ready",
                "Duplicate",
                "Held out",
                "Missing text",
                "Unknown action",
                "Conflict",
                "Conflict",
            ],
        )
        path = ds.seal("fixture", reviewed, {"dedupe": True})
        self.assertEqual(ds.training_rows(path), [("Open my shell", "shell")])
        path.chmod(0o600)
        with path.open("ab") as f:
            f.write(b"changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            ds.training_rows(path)

    def test_snapshot_independent(self):
        key = ds.data.approve("intent", None, "window", "show project number four")
        path = ds.seal(
            "intent", ds.review(ds.data.examples("intent")), {"dedupe": True}
        )
        ds.data.remove("intent", key)
        self.assertEqual(
            ds.training_rows(path), [("show project number four", "window")]
        )

    def test_media(self):
        path = ds.data.ROOT / "test.wav"
        path.write_bytes(b"audio")
        ds.data.approve("voice", path, "", "A sentence")
        reviewed = ds.review(ds.data.examples("voice"))
        archive = ds.seal("voice", reviewed, {"dedupe": True})
        with self.assertRaises(ValueError):
            ds.training_rows(archive)
        (ds.data.ROOT / reviewed[0][0]["media"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            ds.seal("voice", reviewed, {"dedupe": True})

    def test_public_samples(self):
        with patch.object(
            ds,
            "fetch",
            side_effect=[
                {"splits": [{"split": "train", "config": "en"}]},
                {"rows": [{"row": {"text": "example"}}]},
            ],
        ):
            self.assertEqual(
                ds.remote_preview("Hugging Face", "demo/commands")[0],
                [{"text": "example"}],
            )
        with patch.object(
            ds,
            "fetch",
            side_effect=[
                {"datasetFiles": [{"name": "sample.csv", "totalBytes": 13}]},
                b"text\nexample\n",
            ],
        ):
            self.assertEqual(
                ds.remote_preview("Kaggle", "demo/commands")[0], [{"text": "example"}]
            )

    def test_file_bounds(self):
        for name, raw in [
            ("x.json", b"{}"),
            ("x.jsonl", b"4"),
            ("x.csv", b"1" * (ds.LIMIT + 1)),
        ]:
            with self.assertRaises(ValueError):
                ds.parse_file(name, raw)
        self.assertEqual(
            ds.parse_file("x.jsonl", b'{"text":"test"}'), [{"text": "test"}]
        )
