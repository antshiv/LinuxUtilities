import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cke_source
import engine_manager as engine


class EngineTests(unittest.TestCase):
    def test_pin_matches_gitlink(self):
        root = Path(__file__).resolve().parents[1]
        if not (root / ".git").exists():
            self.skipTest("source archive")
        row = subprocess.check_output(
            ["git", "ls-files", "-s", "third_party/C-Kernel-Engine"],
            cwd=root,
            text=True,
        )
        self.assertEqual(row.split()[:2], ["160000", cke_source.REVISION])

    def test_rollback(self):
        with tempfile.TemporaryDirectory() as d, patch.object(engine, "HOME", Path(d)):
            base = Path(d)
            stage = base / "stage"
            stage.mkdir()
            (stage / "run").write_text("next")
            for f in ("run", "ready"):
                (base / f).write_text("working")
            with self.assertRaises(FileNotFoundError):
                engine.activate(stage, ["run", "ready"])
            for f in ("run", "ready"):
                self.assertEqual((base / f).read_text(), "working")

    def test_preserve_custom_checkout(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(cke_source, "revision", return_value="custom"),
            patch.object(cke_source.sp, "run") as run,
        ):
            with self.assertRaises(ValueError):
                cke_source.checkout(Path(d))
            run.assert_not_called()

    def test_incomplete_model_not_ready(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(engine, "HOME", Path(d)),
            patch.object(engine, "CKE", Path(d) / "cke"),
        ):
            (Path(d) / "ready").write_text("not enough")
            self.assertFalse(engine.installed("whisper"))
