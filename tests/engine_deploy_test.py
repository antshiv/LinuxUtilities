"""Isolated deployment, rollback and speech routing checks."""

import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compute_nodes
import engine_deploy as deploy
import native_engines as native


class SpeechDeployment(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for module, key, path in [
            (deploy, "CONFIG", self.root),
            (deploy, "ROUTE", self.root / "route.json"),
            (compute_nodes, "PROFILE", self.root / "compute.json"),
        ]:
            change = patch.object(module, key, path)
            change.start()
            self.addCleanup(change.stop)
        self.route = dict(
            name="cke-tiny", node="", address="", title="TinyASR", limit=27
        )

    def test_format_checks_package_not_display_name(self):
        self.assertEqual(deploy.model_format(self.root), "Native CKE")
        manifest = self.root / "manifest.json"
        manifest.write_text('{"http":{"variants":["stream"]}}')
        window = self.root / "runtime/window"
        window.mkdir(parents=True)
        (window / "model.tzf").write_bytes(b"TZF3" + "sample".encode())
        self.assertEqual(deploy.model_format(self.root), "TZF3")
        manifest.write_text('{"http":{"variants":["stream","int8"]}}')
        self.assertEqual(deploy.model_format(self.root), "TZF3 · INT8 enabled")

    def test_weight_map_mixed_precision(self):
        (self.root / "manifest.json").write_text("{}")
        for role, dtype in (("encoder", "fp32"), ("decoder", "q4_k")):
            folder = self.root / "runtime" / role
            folder.mkdir(parents=True)
            (folder / "weights.bump").touch()
            (folder / "weights_manifest.map").write_text(
                f"# weight|dtype|offset\nw|{dtype}|0\n"
            )
        self.assertEqual(deploy.model_format(self.root), "BUMP · FP32 / Q4_K")

    def test_server_check_does_not_change_route(self):
        with patch.object(deploy, "check_ready", return_value=27) as check:
            self.assertEqual(deploy.worker("health", "cke-whisper"), {"limit": 27})
            check.assert_called_once_with("cke-whisper")
            self.assertFalse(deploy.ROUTE.exists())

    def test_empty_route_and_restart(self):
        with (
            patch.object(deploy, "activate") as start,
            patch.object(native, "discover", return_value=([], "", "")),
        ):
            deploy.ensure_preferred()
            start.assert_not_called()
            deploy.save(self.route)
            self.assertEqual(deploy.preference(), self.route)
            self.assertEqual(deploy.ROUTE.stat().st_mode & 0o777, 0o600)
            self.assertTrue((self.root / "voice-overlay").exists())
            deploy.ensure_preferred()
            start.assert_called_once_with("cke-tiny")
            deploy.save({})
            self.assertFalse(deploy.preference())

    def test_no_implicit_switch(self):
        deploy.save(self.route)
        with (
            patch.object(native, "discover", return_value=([], "/other", "42")),
            patch.object(native, "command") as cmd,
        ):
            with self.assertRaises(RuntimeError):
                deploy.ensure_preferred()
            cmd.assert_not_called()

    def test_unapproved_or_changed_node(self):
        compute_nodes.PROFILE.write_text(
            json.dumps(
                dict(interface="wg0", hub="10.1.0.1", nodes=dict(test="10.1.0.2"))
            )
        )
        with patch.object(deploy.sp, "run") as run:
            for name in ("unknown", "test"):
                with self.assertRaises(ValueError):
                    deploy.remote(name, "decode", "cke-tiny", b"audio", "10.1.0.3")
            with self.assertRaises(ValueError):
                deploy.remote_transcribe("@test/cke-tiny", self.root / "missing.wav")
            run.assert_not_called()

    def test_reject_bad_weights(self):
        fixture = io.BytesIO(gzip.compress(b"corrupt"))
        fixture.geturl = lambda: deploy.TINY
        with patch.object(deploy, "urlopen", return_value=fixture):
            with self.assertRaisesRegex(ValueError, "approved model"):
                deploy.tiny_model(self.root / "window")

    def test_restore_after_failed_health_check(self):
        old = native.Package("old", "/old", "old", "")
        new = native.Package("new", "/new", "new", "")
        states = [([old, new], old.path, "42"), ([old, new], new.path, "43")]
        with (
            patch.object(native, "discover", side_effect=states),
            patch.object(native, "command") as cmd,
            patch.object(deploy, "check_ready", side_effect=RuntimeError),
        ):
            with self.assertRaises(RuntimeError):
                deploy.activate("new")
            self.assertEqual(
                cmd.call_args_list,
                [
                    call("verify", "new"),
                    call("stop", "old"),
                    call("start", "new", native.PORT),
                    call("stop", "new"),
                    call("start", "old", native.PORT),
                ],
            )
            self.assertFalse(deploy.ROUTE.exists())

    def test_existing_worker_skips_build(self):
        item = native.Package("cke-tiny", "/tiny", "Tiny", "")
        with (
            patch.object(native, "discover", return_value=([item], "", "")),
            patch.object(native, "command") as cmd,
            patch.object(deploy, "build") as build,
        ):
            self.assertEqual(deploy.install("tiny"), "cke-tiny")
            cmd.assert_called_once_with("verify", "cke-tiny")
            build.assert_not_called()
