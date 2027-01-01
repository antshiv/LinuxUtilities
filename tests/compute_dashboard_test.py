"""Offline checks for real and synthetic compute snapshots. No SSH connections."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compute_dashboard as dashboard
import compute_probe as probe


class DashboardTest(unittest.TestCase):
    def test_machines_require_explicit_pin(self):
        directory = [{"name": "me", "ip": "10.0.0.3"}, {"name": "worker", "ip": "10.0.0.2"}]
        rows = dashboard.machine_list({"trusted": "10.0.0.1"}, directory, {"10.0.0.3"})
        self.assertEqual(rows[1:], [("trusted", "10.0.0.1", "trusted"),
                                   ("worker", "10.0.0.2", None)])

    def test_catalog_is_not_residency(self):
        info = {8110: dict(ready=True, service_instance_id="a", model="default", models=["a", "b"]),
                8080: dict(mode="schema_scaffold", inference=False),
                11434: {"models": [{"name": "small"}]}}
        with patch.object(probe, "get", side_effect=lambda port, path: info.get(port, {})):
            models, tasks, jobs = probe.services()
            self.assertEqual(models, ["Ollama · small"])
            self.assertIn("CKE · Speech recognition", tasks)
            self.assertFalse(jobs)
            info[8110].update(resident_model="whisper", busy=True)
            models, tasks, jobs = probe.services()
            self.assertIn("CKE · whisper", models)
            self.assertIn("ETA unavailable", dashboard.job_text(jobs[0]))

    def test_cke_live_model(self):
        responses = {"/v1/health": {"mode": "live", "inference": True},
                     "/v1/models": {"data": [{"id": "gemma"}]}}
        with patch.object(probe, "get", side_effect=lambda port, path: responses.get(path, {})):
            self.assertIn("CKE · gemma", probe.services()[0])

    def test_training_eta_requires_recent_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "metrics.jsonl"
            args = ["--progress", str(path)]
            path.write_text('{"step":25,"steps":100,"seconds":20}\n{"step"')
            job = dict(task="Training", **probe.training_progress(args))
            self.assertEqual(job["eta"], 60)
            self.assertIn("1m 00s", dashboard.job_text(job))
            os.utime(path, (1, 1))
            self.assertNotIn("eta", probe.training_progress(args))
            path.write_text('{"step":100,"steps":100,"seconds":99}\n')
            self.assertNotIn("eta", probe.training_progress(args))
            path.write_text("garbage\n")
            self.assertFalse(probe.training_progress(args))

    def test_probe_over_stdin(self):
        # Exercise the exact Python command sent to linked Linux hosts locally.
        source = Path(probe.__file__).read_bytes()
        result = subprocess.run([sys.executable, "-I", "-"], input=source,
                                capture_output=True, check=True, timeout=15)
        with patch.object(dashboard.sp, "run", return_value=result) as run:
            data = dashboard.load_snapshot({}, "worker", lambda data, alias: ["ssh"])
            self.assertGreater(data["total"], 0)
            self.assertEqual(run.call_args.kwargs["input"], source)
            self.assertEqual(run.call_args.args[0][-2:], ["worker", "python3 -I -"])
        with patch.object(dashboard.sp, "run", return_value=subprocess.CompletedProcess([], 0, b'{}')):
            with self.assertRaises(ValueError):
                dashboard.load_snapshot({}, "worker", lambda data, alias: ["ssh"])

class HubTests(unittest.TestCase):
    def test_pause_and_resume(self):
        from unittest.mock import Mock
        panel = dashboard.Dashboard.__new__(dashboard.Dashboard)
        panel.widgets = dict.fromkeys([None, "hub", "one", "two", "three"])
        panel.pool = Mock()
        panel.busy = set()
        panel.remote_ready = False
        panel.poll(True)
        self.assertEqual(panel.busy, {None})
        panel.remote_ready = True
        panel.poll(True)
        self.assertEqual(panel.busy, set(panel.widgets))
