import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import engine_manager as engine
import model_runner as runner
import voice_kokoro


class ProductionCKE(unittest.TestCase):
    def test_new_voice_profile_requires_opt_in_before_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            for args in (["setup"], ["setup", "--tts"], ["serve"]):
                result = subprocess.run(
                    [sys.executable, ROOT / "voice", *args],
                    env=dict(os.environ, VOICE_HOME=folder, PATH="/nonexistent"),
                    capture_output=True, text=True, timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--build-tools", result.stderr)
                self.assertFalse((Path(folder) / "cke").exists())

    def test_build_policy_before_side_effects(self):
        with patch.object(engine.sp, "run") as launch:
            for key in ("whisper", "parakeet", "cohere-nano", "cohere-2", "kokoro"):
                with self.assertRaisesRegex(ValueError, "PyTorch"):
                    engine.update(key)
            with self.assertRaisesRegex(ValueError, "PyTorch"):
                runner.prepare_runtime("tabpfn")
            with patch.object(voice_kokoro, "tts_ready", return_value=False):
                with self.assertRaisesRegex(ValueError, "PyTorch"):
                    voice_kokoro.prepare_tts()
            launch.assert_not_called()

    def test_explicit_source_build(self):
        with patch.object(engine, "CKE", Path("/nonexistent")), patch.object(engine.sp, "run") as run:
            engine.update("whisper", build_tools=True)
            self.assertIn("--build-tools", run.call_args.args[0])

    def test_gguf_recipes_exclude_torch(self):
        for key in ("qwen", "digest", "embedding"):
            with patch.object(runner, "PY", Path(sys.executable)), patch.object(
                runner.sp, "run", return_value=subprocess.CompletedProcess([], 1)
            ), patch.object(runner, "invoke") as invoke:
                def check(cmd):
                    self.assertEqual(Path(cmd[cmd.index("--constraint")+1]).read_text(), "torch<0\n")
                    self.assertNotIn("torch", cmd)
                    if key == "embedding":
                        self.assertEqual(cmd[cmd.index("--constraint")+2:], ["numpy", "gguf"])
                invoke.side_effect = check
                runner.prepare_runtime(key)
                invoke.assert_called_once()

    def test_ready_speech_needs_no_builder(self):
        with patch.object(voice_kokoro, "tts_ready", return_value=True), patch.object(engine.sp, "run") as run:
            voice_kokoro.prepare_tts()
            run.assert_not_called()

    def test_runtime_packages_exclude_build_dependencies(self):
        for name in ("scripts/package_portable.sh", "install-voice"):
            control = (ROOT / name).read_text().splitlines()
            depends = next(line for line in control if line.startswith("Depends:"))
            for package in ("build-essential", "python3-venv", "cmake", "libssl-dev", "torch"):
                self.assertNotIn(package, depends)

    def test_inventory_does_not_prepare_models(self):
        with patch.object(runner, "prepare_runtime") as prepare, patch.object(
            engine, "update"
        ) as update, patch.object(engine.cke_source, "checkout") as checkout:
            info = engine.inventory()["capabilities"]
            for key in ("whisper", "kokoro", "tabpfn"):
                self.assertTrue(info[key]["requires_torch_build"])
            for key in ("embedding", "qwen", "digest", "cohere"):
                self.assertFalse(info[key]["requires_torch_build"])
            prepare.assert_not_called()
            update.assert_not_called()
            checkout.assert_not_called()
