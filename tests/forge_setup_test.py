import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PRIMARY = "ssh://git@primary:2222/team/project.git"
FALLBACK = "ssh://git@replica:2222/team/project.git"


class ForgeSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.config = self.home / ".config/linuxutilities/forge.json"
        self.args = ["add", "Project", "--primary", PRIMARY, "--fallback", FALLBACK]

    def launch(self, *args, check=True):
        return subprocess.run([ROOT / "linuxutilities", "forge", *args],
                              env=dict(os.environ, HOME=str(self.home)),
                              text=True, capture_output=True, check=check)

    def test_fetch_only_and_idempotent(self):
        ssh = self.home / "ssh config"
        ssh.touch()
        for _ in range(2):
            self.launch(*self.args, "--ssh-config", str(ssh))
        data = json.loads(self.config.read_text())
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        entry = data["repositories"]["Project"]
        self.assertEqual(set(entry), {"primary", "fallback", "ssh", "fallback_ssh"})
        self.assertEqual(entry["ssh"], entry["fallback_ssh"])
        self.assertIn("StrictHostKeyChecking=yes", entry["ssh"])
        self.assertIn("pending", self.launch().stdout)
        self.assertFalse((self.home / ".local").exists())

    def test_conflict_and_unrelated_entries(self):
        self.launch(*self.args)
        before = self.config.read_bytes()
        self.assertNotEqual(self.launch(*self.args[:-1], PRIMARY, check=False).returncode, 0)
        self.assertNotEqual(self.launch(*self.args[:-1], FALLBACK + ".git", check=False).returncode, 0)
        self.assertEqual(before, self.config.read_bytes())
        self.launch("add", "Second", *self.args[2:])
        self.assertEqual(len(json.loads(self.config.read_text())["repositories"]), 2)

    def test_reject_unsafe_settings(self):
        for value in ("file:///repo", "ssh://git:password@host/team/repo.git", "-option"):
            self.assertNotEqual(self.launch(*self.args[:-1], value, check=False).returncode, 0)
        self.assertFalse(self.config.exists())

    def test_status_during_refresh(self):
        self.launch(*self.args)
        root = self.home / ".local/share/linuxutilities/forge"
        root.mkdir(parents=True)
        (root / "Project.json").write_text('{"source":"fallback"}')
        with (root / ".sync.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("fallback", self.launch("status").stdout)
