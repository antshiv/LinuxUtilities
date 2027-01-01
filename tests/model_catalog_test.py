import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compute_probe as probe
import engine_manager as manager
import model_catalog as catalog
import model_runner as runner


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.host = {"ram": 32, "available": 20, "disk": 30, "threads": 8}

    def test_groups_and_recipes(self):
        self.assertTrue(
            {
                "ASR",
                "TTS",
                "OCR",
                "Embeddings",
                "Decode",
                "Digestion",
                "Tables",
                "Robotics",
            }
            <= {m.group for m in catalog.MODELS.values()}
        )
        for key, model in catalog.MODELS.items():
            if model.runner:
                self.assertTrue(model.disk and model.ram)
                self.assertEqual(model.runner == "voice", key in manager.CATALOG)

    def test_small_machine_and_pressure(self):
        self.assertEqual(
            catalog.assess("qwen", dict(self.host, ram=4, available=3))[0], "Blocked"
        )
        self.assertIn("48 GiB", catalog.assess("qwen35", self.host)[1])
        self.assertEqual(
            catalog.assess("qwen", dict(self.host, available=2))[0], "Caution"
        )
        self.assertEqual(
            catalog.assess("qwen", dict(self.host, threads=1))[0], "Caution"
        )
        low = dict(self.host, disk=1)
        self.assertEqual(catalog.assess("qwen", low)[0], "Blocked")
        self.assertEqual(catalog.assess("qwen", low, False)[0], "Ready")

    def test_no_preview_execution(self):
        with patch.object(runner, "run") as run, self.assertRaises(ValueError):
            manager.execute("smol")
        run.assert_not_called()

    def test_bad_download_preserves_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "model"
            dest.write_bytes(b"previous")
            digest = hashlib.sha256(b"valid").hexdigest()
            for payload in (b"wrong", b"oversize"):
                with (
                    patch.object(runner, "urlopen", return_value=io.BytesIO(payload)),
                    self.assertRaises(ValueError),
                ):
                    runner.fetch("https://example.invalid", dest, digest, 6)
                self.assertEqual(dest.read_bytes(), b"previous")
            with patch.object(runner, "urlopen", return_value=io.BytesIO(b"valid")):
                runner.fetch("https://example.invalid", dest, digest, 6)
            with patch.object(runner, "urlopen") as get:
                runner.fetch("https://example.invalid", dest, digest, 6)
                get.assert_not_called()

    def test_embedded_vectors_do_not_verify_decoder(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(runner, "BASE", Path(d)),
            patch.object(runner, "PY", Path(sys.executable)),
        ):
            mark = runner.marker("embedding")
            mark.parent.mkdir()
            mark.write_text(runner.cke_source.REVISION)
            self.assertFalse(runner.verified("embedding"))
            (mark.parent / "qwen.gguf").write_bytes(b"data")
            self.assertTrue(runner.verified("embedding"))
            self.assertFalse(runner.verified("qwen"))
            self.assertFalse(runner.verified("digest"))
            mark.write_text("older")
            self.assertFalse(runner.verified("embedding"))

    def test_probe_requires_classifier_files(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict("os.environ", VOICE_HOME=d),
            patch.object(probe.shutil, "which", return_value=None),
        ):
            folder = Path(d) / "capabilities/tabpfn"
            (folder / "bundle").mkdir(parents=True)
            (folder / "verified").write_text(runner.cke_source.REVISION)
            self.assertNotIn("TabPFN v1 tables", list(probe.installed_cke()))
            for name in ("classify", "weights.arena"):
                (folder / "bundle" / name).write_bytes(b"data")
            self.assertIn("TabPFN v1 tables", list(probe.installed_cke()))
