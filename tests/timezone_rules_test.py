import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, call
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import timezone_rules as tz


class ClockTests(unittest.TestCase):
    def test_vancouver_after_last_spring_forward(self):
        ref = tz.reference_zone("America/Vancouver")
        old = ZoneInfo("America/Los_Angeles")
        now = datetime(2026, 12, 31, 14, 15, tzinfo=timezone.utc)
        self.assertEqual(tz.display(now, ref), "07:15 UTC-07:00")
        self.assertEqual(tz.display(now, old), "06:15 UTC-08:00")
        self.assertEqual(tz.first_difference(old, ref, now), now)
        self.assertEqual(tz.first_difference(old, ref, now.replace(month=7)),
                         datetime(2026, 11, 1, 9, 15, tzinfo=timezone.utc))

    def test_global_rules(self):
        now = datetime(2026, 12, 31, 14, 15, tzinfo=timezone.utc)
        paris = tz.reference_zone("Europe/Paris")
        self.assertEqual(tz.display(now, paris), "15:15 UTC+01:00")
        self.assertEqual(tz.display(now.replace(month=7), paris), "16:15 UTC+02:00")
        self.assertEqual(tz.display(now, tz.reference_zone("Asia/Kolkata")), "19:45 UTC+05:30")

    def test_unsafe_paths(self):
        for name in ("../etc/shadow", "/etc/passwd", "America//Vancouver", ""):
            with self.assertRaises(ValueError):
                tz.read_zone(tz.SYSTEM, name)

    def test_stale_install(self):
        with tempfile.TemporaryDirectory() as root, patch.object(tz, "SYSTEM", Path(root)):
            (tz.SYSTEM / "tzdata.zi").write_text("# version 2025b\n")
            (tz.SYSTEM / "America").mkdir()
            (tz.SYSTEM / "America/Vancouver").write_bytes(
                Path("/usr/share/zoneinfo/America/Los_Angeles").read_bytes())
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(tz.check("America/Vancouver"), 1)
            self.assertIn("UTC-07:00", output.getvalue())

    def test_newer_distro_wins(self):
        with patch.object(tz, "version", side_effect=["2027a", "2026f"]), \
             patch.object(tz, "reference_zone") as compile_zone, redirect_stdout(io.StringIO()):
            self.assertEqual(tz.check("Etc/UTC"), 0)
            compile_zone.assert_not_called()

    def test_cancel(self):
        with patch("builtins.input", return_value=""), patch.object(sys.stdin, "isatty", return_value=True), \
             patch.object(tz.subprocess, "run") as run, redirect_stdout(io.StringIO()):
            self.assertEqual(tz.update(), 2)
            run.assert_not_called()

    def test_update_is_targeted(self):
        with patch("builtins.input", return_value="y"), patch.object(sys.stdin, "isatty", return_value=True), \
             patch.object(tz.subprocess, "run") as run, patch.object(tz, "check", return_value=0), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(tz.update(), 0)
            apt = ["/usr/bin/sudo", "/usr/bin/apt-get"]
            self.assertEqual(run.call_args_list, [
                call(apt + ["update"], check=True),
                call(apt + ["--no-remove", "install", "--only-upgrade", "tzdata"], check=True)])
