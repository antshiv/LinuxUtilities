"""Consumer installs must never call a model builder, even on failure."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import engine_manager
import worker_release as releases


class NativeSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, HOME=tmp.name, XDG_CONFIG_HOME=tmp.name,
                                    LINUXUTILITIES_ASR_HOME=str(self.root / "asr")))
        self.enterContext(patch.object(releases, "BUNDLED", self.root / "workers.json"))
        self.enterContext(patch.object(engine_manager, "HOME", self.root / "voice"))
        self.enterContext(patch.object(engine_manager, "CKE", self.root / "voice/cke"))

        # These paths are cached when the modules load, before HOME is patched.
        import voice_kokoro
        self.enterContext(patch.object(engine_manager.model_runner, "BASE", self.root / "voice/capabilities"))
        self.enterContext(patch.object(engine_manager.voice_models, "HOME", self.root / "voice"))
        self.enterContext(patch.object(voice_kokoro, "TTS", self.root / "voice/tts/bin/python"))

    def fixture(self):
        src = self.root / "native"
        src.mkdir()
        # A harmless ELF stands in for --verify. This does not exercise model inference.
        shutil.copy("/usr/bin/true", src / "worker")
        (src / "manifest.json").write_text(json.dumps({
            "schema": "cke.native.worker.v1", "circuit": "whisper_audio_frontend",
            "http": {"loopback": True, "post": "/v1/audio/transcriptions", "media": "audio/wav"}}))
        sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in src.iterdir())
        (src / "SHA256SUMS").write_text(sums)
        release = dict(source=str(src), arch=platform.machine(), sha256=hashlib.sha256(sums.encode()).hexdigest())
        releases.BUNDLED.write_text(json.dumps({"whisper": release}))
        return src

    def test_clean_offline_and_no_build_fallback(self):
        with patch.object(engine_manager, "update") as update, patch.object(
                engine_manager.model_runner, "run") as build:
            self.assertIn("No compatible", releases.setup())
            for key in ("whisper", "cohere", "indra", "qwen", "tabpfn", "kokoro"):
                with self.assertRaisesRegex(ValueError, "No compatible"):
                    engine_manager.execute(key)
            build.assert_not_called()
            update.assert_not_called()
        self.assertFalse((self.root / "voice").exists())

    def test_installed_and_pinned(self):
        self.fixture()
        self.assertIn("verified", releases.setup())
        self.assertIn("preserved", releases.setup())
        self.assertEqual(releases.provision(), "cke-whisper")
        path = self.root / "asr/packages/cke-whisper"
        self.assertTrue(releases.native_engines.describe("cke-whisper", str(path)).usable)
        (path / "SHA256SUMS").write_text("changed")
        with self.assertRaises(RuntimeError):
            releases.native_engines.command("verify", "cke-whisper")

    def test_bad_digest_never_activated(self):
        src = self.fixture()
        (src / "SHA256SUMS").write_text("untrusted")
        with self.assertRaises(RuntimeError):
            releases.setup()
        self.assertEqual(releases.native_engines.command("list"), "")

    def test_incompatible_platform_no_fetch(self):
        with patch.object(releases, "inventory", return_value={"whisper": {
                "arch": platform.machine(), "glibc": "999.0", "sha256": "1"*64,
                "source": "https://example.invalid"}}), patch.object(releases, "urlopen") as fetch:
            self.assertIn("No compatible", releases.setup())
            fetch.assert_not_called()
