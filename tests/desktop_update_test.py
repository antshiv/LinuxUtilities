from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import desktop_update as update


class UpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.source, self.client = home / "origin", home / "client"
        self.source.mkdir()
        self.git("init", "-b", "main")
        self.commit("echo first")
        self.git("clone", str(self.source), str(self.client))
        self.before = self.git("rev-parse", "HEAD")
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch.object(update, "ROOT", self.client))
        self.enterContext(patch.object(update, "SOURCE", str(self.source)))
        run = update.run
        self.enterContext(patch.object(update, "run", lambda *args, cwd=self.client, **kw:
                                       run(*args, cwd=cwd, **kw)))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.source, text=True,
                                       stderr=subprocess.PIPE).strip()

    def commit(self, command):
        (self.source / "build_linux_control_center.sh").write_text(
            "set -e\nmkdir -p build/bin\n" + command + " > build/bin/linux_control_center\n")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "version")
        return self.git("rev-parse", "HEAD")

    def test_preview_fast_forward_and_local_files(self):
        self.assertEqual(update.check(), (self.before, self.before))
        target = self.commit("echo second")
        custom = self.client / "src/control-center/local.h"
        custom.parent.mkdir(parents=True)
        custom.write_text("preserved")
        self.assertEqual(update.check(), (self.before, target))
        self.assertEqual(update.git("rev-parse", "HEAD"), self.before)
        update.install(target)
        self.assertEqual(update.git("rev-parse", "HEAD"), target)
        self.assertEqual(update.check(), (target, target))
        self.assertEqual((self.client / "build/bin/linux_control_center").read_text(), "second\n")
        self.assertEqual(custom.read_text(), "preserved")

    def test_stale_target_build_failure_and_dirty_build_script(self):
        target = self.commit("exit 1")
        for sha in (self.before, target):
            with self.assertRaises(RuntimeError):
                update.install(sha)
            self.assertEqual(update.git("rev-parse", "HEAD"), self.before)
        target = self.commit("echo third")
        (self.client / "build_linux_control_center.sh").write_text("local")
        with self.assertRaisesRegex(RuntimeError, "local build"):
            update.install(target)
        self.assertEqual(update.git("rev-parse", "HEAD"), self.before)
