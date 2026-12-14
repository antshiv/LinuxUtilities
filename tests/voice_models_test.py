import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import voice_http
import voice_models as models
import voice_picker


class ModelTest(unittest.TestCase):
    def test_cohere_requires_eos_and_full_coverage(self):
        report = dict(status="pass", transcript="words", covered_samples=16000,
                      chunks=[dict(eos_reached=True), dict(eos_reached=False)])
        for key in models.V2:
            with self.assertRaises(ValueError):
                models.transcript(key, report, 16000)
        report["chunks"][1]["eos_reached"] = True
        with self.assertRaises(ValueError):
            models.transcript("cohere-2", report, 16001)
        self.assertEqual(models.transcript("cohere-nano", report, 16000), "words")

    def test_original_cohere_has_its_own_report(self):
        report = dict(status="PASS", decode=dict(transcript="hello", eos=True))
        self.assertEqual(models.transcript("cohere", report, 100), "hello")
        report["decode"]["eos"] = False
        with self.assertRaises(ValueError):
            models.transcript("cohere", report, 100)

    def test_parakeet_requires_exact_coverage(self):
        report = dict(status="pass", checks=dict(source_coverage_exact=True),
                      source_coverage=dict(complete=True), transcript="one")
        self.assertEqual(models.transcript("parakeet", report, 10), "one")
        report["checks"]["source_coverage_exact"] = False
        with self.assertRaises(ValueError):
            models.transcript("parakeet", report, 10)

    def test_reject_unsupported_cpu_before_download(self):
        with patch.object(Path, "read_text", return_value="flags avx2"):
            with self.assertRaisesRegex(ValueError, "AVX-512"):
                models.preflight("cohere-2")
            models.preflight("parakeet")

    def test_picker_excludes_missing_and_stale_models(self):
        with tempfile.TemporaryDirectory() as d, patch.object(models, "HOME", Path(d)), \
                patch.object(voice_picker, "whisper_available", return_value=False):
            py = Path(d)/"cke/.venv/bin/python"
            py.parent.mkdir(parents=True)
            py.touch()
            out = Path(d)/"engines/parakeet"
            out.mkdir(parents=True)
            (out/"ready.json").write_text(json.dumps(dict(source=models.SOURCES["parakeet"],
                                                         files={"weights.bump": 5})))
            self.assertFalse(models.ready("parakeet"))
            (out/"weights.bump").write_text("hello")
            self.assertEqual(voice_picker.choices(False), [("1", models.NAMES["parakeet"], "Live")])
            self.assertEqual(voice_picker.choices(True, "ryzen para")[0][0], "p")
            (out/"weights.bump").write_text("hi")
            self.assertFalse(models.ready("parakeet"))

    def test_client_requires_known_service_and_model(self):
        data = dict(ready=True, service_instance_id="abc", model="cohere-nano",
                    capabilities=dict(schema="linuxutilities.cke.asr.v1", audio=dict(max_seconds=28)))
        with patch.object(voice_http, "request", return_value=data):
            self.assertEqual(voice_http.identity(8110), ("abc", "CKE Cohere 2 Nano server"))
            data["model"] = "unknown"
            with self.assertRaises(ValueError):
                voice_http.identity(8110)
            data["capabilities"]["schema"] = "cke.whisper.capabilities.v1"
            self.assertEqual(voice_http.health(8110), "abc")

    def test_catalog_uses_default_even_if_another_model_is_loaded(self):
        data = dict(ready=True, service_instance_id="boot", model="cohere-nano",
                    model_family="cohere_asr_v2", models=["cohere-nano", "parakeet"],
                    loaded_model="parakeet",
                    capabilities=dict(schema="cke.asr.capabilities.v1", audio=dict(max_seconds=28)))
        with patch.object(voice_http, "request", return_value=data):
            self.assertEqual(voice_http.identity(8110), ("boot", "CKE Cohere 2 Nano server"))
            data["model_family"] = "parakeet_tdt"
            with self.assertRaises(ValueError):
                voice_http.identity(8110)
            data["model"] = "parakeet"
            self.assertEqual(voice_http.identity(8110), ("boot", "CKE Parakeet TDT v3 server"))
            data["models"] = []
            with self.assertRaises(ValueError):
                voice_http.identity(8110)
