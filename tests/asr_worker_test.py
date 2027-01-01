"""Offline manager tests only. No ASR model, system service or audio is used."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class NativeReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.home = self.base / "private state"
        self.src = self.base / "source files"
        self.src.mkdir()
        # An ELF that rejects unknown arguments, deliberately not a model or a test of ASR accuracy.
        shutil.copy("/usr/bin/grep", self.src / "worker")
        self.manifest = {
            "schema": "cke.native.worker.v1",
            "http": {
                "loopback": True,
                "post": "/v1/audio/transcriptions",
                "schema": "cke.tinyasr.capabilities.v1",
            },
        }
        (self.src / ".metadata").write_bytes(b"asset")
        (self.src / "inspection").mkdir()
        (self.src / "inspection/report.html").write_text("report")
        self.seal()

        # Stub every service call. Never start or stop the user's running service.
        self.stub("systemctl", """
case "$2" in
    is-active) test -f "$TEST_BASE/active" || exit 3 ;;
    show)
        case "$5" in
            Description) cat "$TEST_BASE/active" ;;
            MainPID) echo 65124 ;;
            WorkingDirectory) echo "$LINUXUTILITIES_ASR_HOME/packages/tiny" ;;
            *) echo ActiveState=active ;;
        esac ;;
    stop) rm "$TEST_BASE/active" ;;
    *) exit 3 ;;
esac
""")
        self.stub("systemd-run", """
printf '%s\\n' "$@" > "$TEST_BASE/argv"
echo "LinuxUtilities ASR $LINUXUTILITIES_ASR_HOME" > "$TEST_BASE/active"
""")
        self.stub("ss", """echo 'LISTEN 0 9 127.0.0.1:18086 0.0.0.0:* users:(("worker",pid=65124,fd=4))'""")

    def stub(self, name, body):
        stub = self.base / name
        stub.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        stub.chmod(0o700)

    def seal(self):
        (self.src / "manifest.json").write_text(json.dumps(self.manifest))
        checksums = []
        for path in self.src.rglob("*"):
            if path.is_file() and path.name != "SHA256SUMS":
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                checksums.append(f"{digest}  {path.relative_to(self.src)}\n")
        (self.src / "SHA256SUMS").write_text("".join(checksums))

    def cli(self, *args, fail=False, portable=False):
        result = subprocess.run(
            [ROOT / ("scripts/portable-launcher" if portable else "linuxutilities"), "asr", *args],
            cwd=self.base,
            env={
                "PATH": f"{self.base}:/usr/bin:/bin",
                "HOME": str(self.base),
                "TEST_BASE": str(self.base),
                "LINUXUTILITIES_ASR_HOME": str(self.home),
            },
            capture_output=True, text=True, timeout=6,
        )
        self.assertEqual(result.returncode == 0, not fail, result)
        return result.stderr if fail else result.stdout.strip()

    def test_install_discovery_and_move(self):
        original = Path(self.cli("install", "tiny", self.src))
        self.assertEqual(self.cli("list", portable=True), f"tiny\t{original}")
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertIn("--verify", self.cli("verify", "tiny", fail=True))
        self.assertIn("--capabilities", self.cli("capabilities", "tiny", fail=True))
        self.cli("install", "tiny", self.src, fail=True)
        self.cli("relocate", "tiny", self.src, fail=True)
        moved = self.base / "relocated bundle"
        self.cli("relocate", "tiny", moved)
        self.assertFalse(original.exists())
        self.assertEqual(self.cli("path", "tiny"), str(moved))
        self.assertEqual((moved / ".metadata").read_bytes(), b"asset")
        self.assertTrue((moved / "inspection/report.html").exists())
        (moved / "worker").write_bytes(b"damaged")
        self.cli("verify", "tiny", fail=True)
        self.cli("start", "tiny", "18086", fail=True)
        self.assertFalse((self.base / "argv").exists())

    def test_bad_packages_never_appear(self):
        self.cli("install", "../escape", self.src, fail=True)
        (self.src / "injected.so").write_bytes(b"unlisted")
        self.cli("install", "extra", self.src, fail=True)
        (self.src / "injected.so").unlink()
        (self.src / "link").symlink_to(self.src / "worker")
        self.cli("install", "link", self.src, fail=True)
        (self.src / "link").unlink()
        (self.src / ".metadata").write_bytes(b"changed")
        self.cli("install", "broken", self.src, fail=True)
        self.manifest["http"]["loopback"] = False
        self.seal()
        self.cli("install", "public", self.src, fail=True)
        self.manifest["http"]["loopback"] = True
        (self.src / "worker").write_text("#!/bin/sh\nexit 0\n")
        self.seal()
        self.cli("install", "wrapper", self.src, fail=True)
        self.assertEqual(self.cli("list"), "")
        self.assertEqual(list((self.home / "packages").iterdir()), [])

    def test_loopback_lifecycle(self):
        self.cli("install", "tiny", self.src)
        for invalid in ["0", "22", "65536", "--host", "1+2000"]:
            self.cli("start", "tiny", invalid, fail=True)
        self.assertIn("127.0.0.1:18086", self.cli("start", "tiny", "18086"))
        argv = (self.base / "argv").read_text().splitlines()
        self.assertEqual(argv[-8:], [
            "/usr/bin/env", "-i", "PATH=/nonexistent", "CK_NUM_THREADS=4",
            "./worker", "--server", "--port", "18086",
        ])
        self.assertIn("ActiveState=active", self.cli("status"))
        self.cli("start", "tiny", "18086", fail=True)
        self.cli("relocate", "tiny", self.base / "other", fail=True)
        self.cli("restart", "tiny", "18086")
        self.cli("install", "other", self.src)
        self.cli("stop", "other", fail=True)
        self.assertTrue((self.base / "active").exists())
        self.cli("stop", "tiny")
        self.assertIn("ActiveState=inactive", self.cli("status"))
        (self.base / "active").write_text("Unrelated service\n")
        self.cli("stop", fail=True)
        self.assertTrue((self.base / "active").exists())

    def test_refuse_ambiguous_paths(self):
        installed = Path(self.cli("install", "tiny", self.src))
        for path in ["unsafe%u", "line\nfeed", "back\\slash"]:
            self.cli("relocate", "tiny", self.base / path, fail=True)
        redirect = self.base / "redirect"
        redirect.symlink_to(self.base / "future")
        self.cli("relocate", "tiny", redirect, fail=True)
        (self.home / "logs/tiny.log").symlink_to(self.src / "worker")
        self.cli("start", "tiny", "18086", fail=True)
        self.assertFalse((self.base / "argv").exists())
        self.assertEqual(self.cli("path", "tiny"), str(installed))

    def test_failed_readiness_cleans_up_unit(self):
        self.cli("install", "tiny", self.src)
        for probe in ["exit 1", "echo 'LISTEN 0 9 0.0.0.0:18086 0.0.0.0:* pid=65124,fd=3'"]:
            self.stub("ss", probe)
            self.cli("start", "tiny", "18086", fail=True)
            self.assertFalse((self.base / "active").exists())
