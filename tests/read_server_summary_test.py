import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/read_server_summary.py"
SPEC = importlib.util.spec_from_file_location("read_server_summary", SCRIPT)
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


class ReadServerSummaryTest(unittest.TestCase):
    def test_local_summary_and_path_boundary(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(reader.Path, "home", return_value=Path(temp)):
            path = Path(temp) / "server_summary.txt"
            path.write_text("Latest update.\n", encoding="utf-8")
            self.assertEqual(reader.read_summary("local", "server_summary.txt"), "Latest update.")
            self.assertEqual(reader.read_summary("local", "server_summary.txt", max_age_seconds=60),
                             "Latest update.")
            old = time.time() - 3600
            os.utime(path, (old, old))
            with self.assertRaisesRegex(ValueError, "stale"):
                reader.read_summary("local", "server_summary.txt", max_age_seconds=60)
            path.write_bytes(b"x" * (reader.MAX_BYTES + 1))
            with self.assertRaisesRegex(ValueError, "16 KiB"):
                reader.read_summary("local", "server_summary.txt")
            with self.assertRaises(ValueError):
                reader.read_summary("local", "../private.txt")

    @patch.object(reader.subprocess, "run")
    def test_remote_summary_and_explicit_playback(self, run):
        run.return_value.stdout = b"Remote update.\n"
        self.assertEqual(reader.read_summary("p3"), "Remote update.")
        self.assertEqual(run.call_args.args[0][0], "ssh")
        reader.play_summary("Remote update.")
        self.assertEqual(run.call_count, 1)
        reader.play_summary("Remote update.", system_voice=True)
        self.assertEqual(run.call_args.args[0][0], "spd-say")

    @patch.object(reader.time, "time", return_value=1000)
    @patch.object(reader.subprocess, "run")
    def test_remote_age_and_bounded_read(self, run, _clock):
        run.return_value.stdout = b"950\nRecent update.\n"
        self.assertEqual(reader.read_summary("p3", max_age_seconds=60), "Recent update.")
        self.assertIn("head -c", run.call_args.args[0][-1])
        run.return_value.stdout = b"500\nOld update.\n"
        with self.assertRaisesRegex(ValueError, "stale"):
            reader.read_summary("p3", max_age_seconds=60)

    def test_normal_cli_requires_fresh_summary(self):
        with patch.object(sys, "argv", ["read_server_summary.py", "--host", "p3"]), \
                patch.object(reader, "read_summary", return_value="Current update") as read, \
                patch.object(reader, "play_summary"):
            self.assertEqual(reader.main(), 0)
        read.assert_called_once_with("p3", reader.DEFAULT_PATH, max_age_seconds=7200)


if __name__ == "__main__":
    unittest.main()
