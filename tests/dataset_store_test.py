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

    def test_catalog_without_search_or_file_downloads(self):
        def listing(url, *, headers):
            self.assertIn("sort=downloads", url)
            self.assertNotIn("search=", url)
            headers["link"] = (
                '<https://huggingface.co/api/datasets?cursor=a%2Bb>; rel="next"'
            )
            return [
                {
                    "id": "org/speech",
                    "tags": ["license:mit", "language:en"],
                    "downloads": 1250,
                    "gated": True,
                }
            ]

        with patch.object(ds, "fetch", side_effect=listing) as request:
            rows, cursor = ds.search("Hugging Face")
            self.assertEqual(request.call_count, 1)
            self.assertEqual(cursor, "a+b")
            self.assertEqual(rows[0]["license"], "mit")
            self.assertEqual(rows[0]["downloads"], "1,250")
            self.assertIn("Gated", rows[0]["details"])
        with patch.object(
            ds, "fetch", return_value=[{"ref": "org/demo", "totalBytes": 1048576}] * 20
        ) as request:
            rows, page = ds.search("Kaggle")
            self.assertEqual(request.call_count, 1)
            self.assertIn("sortBy=hottest", request.call_args.args[0])
            self.assertEqual(page, 2)
            self.assertIn("1.00 MiB", rows[0]["details"])
            ds.search("Kaggle", "speech & audio", page)
            self.assertIn("search=speech+%26+audio", request.call_args.args[0])
            self.assertIn("page=2", request.call_args.args[0])

    def test_goal_filters_and_paging(self):
        def listing(url, *, headers):
            headers["link"] = ""
            return []

        with patch.object(ds, "fetch", side_effect=listing) as request:
            ds.search(
                "Hugging Face",
                "english",
                "next",
                "Decision · commands",
                "Recently updated",
            )
            url = request.call_args.args[0]
            for part in [
                "search=intent+english",
                "task_categories%3Atext-classification",
                "cursor=next",
                "sort=lastModified",
            ]:
                self.assertIn(part, url)
        with patch.object(ds, "fetch", return_value=[]) as request:
            ds.search("Kaggle", goal="Preference tuning")
            self.assertIn("search=rlhf", request.call_args.args[0])

    def test_plans_do_not_store_sample_values_or_enable_other_trainers(self):
        rows = [
            {"text": "open a private session now", "label": "shell"},
            {"text": "unknown", "label": "other"},
        ]
        plan = ds.training_plan(
            "Kaggle", "test/demo", "Decision · commands", "CKE FP32", True, rows
        )
        self.assertIn("1/2 eligible", plan["assessment"])
        path = ds.save_plan(plan)
        self.assertNotIn("private session", path.read_text())
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        for goal, (_, _, _, methods) in ds.GOALS.items():
            for method in methods:
                result = ds.training_plan(
                    "Kaggle", "test/demo", goal, method, False, rows
                )
                self.assertNotIn("eligible", result["assessment"])
                if method not in ("CKE FP32", "Any method"):
                    self.assertIn(
                        "Planning only",
                        ds.training_plan("Kaggle", "test/demo", goal, method, True)[
                            "assessment"
                        ],
                    )
        with self.assertRaises(ValueError):
            ds.training_plan(
                "Kaggle", "test/demo", "Decision · commands", "QLoRA", True
            )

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
            ("x.csv", b"text,text\na,b"),
            ("x.csv", b",action\na,b"),
            ("x.json", b"null"),
            ("x.json", b"{}"),
            ("x.jsonl", b"4"),
            ("x.csv", b"1" * (ds.LIMIT + 1)),
        ]:
            with self.assertRaises(ValueError):
                ds.parse_file(name, raw)
        self.assertEqual(
            ds.parse_file("x.jsonl", b'{"text":"test"}'), [{"text": "test"}]
        )
