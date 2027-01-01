import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import forge_enroll as enroll
from forge_deploy_key import register


class DeviceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config = self.base / "forge.json"
        self.args = ("org/project", "main-host", "hub")
        self.hosts = {
            "main-host": ("10.0.0.2", "ssh-ed25519 " + "A" * 68),
            "hub": ("10.0.0.1", "ssh-ed25519 " + "B" * 68),
        }
        self.posts = []

        def server(alias, project, title="", public=""):
            if public:
                self.posts.append((alias, public))
            return self.hosts[alias]

        self.enterContext(
            patch.multiple(enroll, BASE=self.base, CONFIG=self.config, server=server)
        )
        self.enterContext(patch.dict(os.environ, HOME=str(self.base)))
        real_run = subprocess.run

        def run(command, **kwargs):
            if command[0] == "git":
                self.assertEqual(command[1], "ls-remote")
                self.assertIn("GIT_SSH_COMMAND", kwargs["env"])
                return subprocess.CompletedProcess(
                    command, self.failure, "a" * 40 + "\trefs/heads/main"
                )
            self.assertEqual(command[0], "ssh-keygen")
            return real_run(command, **kwargs)

        self.failure = 0
        self.enterContext(patch.object(enroll.sp, "run", side_effect=run))

    def test_check_is_read_only_and_rejects_unsafe_aliases(self):
        enroll.enroll(*self.args, check=True)
        self.assertFalse(list(self.base.iterdir()))
        self.assertFalse(self.posts)
        for args in [
            ("org/../repo", "one", "two"),
            ("org/repo", "-Ffile", "hub"),
            ("org/repo", "hub", "hub"),
        ]:
            with self.assertRaises(ValueError):
                enroll.enroll(*args)

    def test_retries_keep_one_private_key_and_pin_hosts(self):
        self.failure = 1
        with self.assertRaisesRegex(ValueError, "could not read"):
            enroll.enroll(*self.args)
        self.assertFalse(self.config.exists())
        self.failure = 0
        for _ in range(2):
            enroll.enroll(*self.args)
        self.assertEqual(len({pub for _, pub in self.posts}), 1)
        self.assertEqual(self.posts[0][1].split()[0], "ssh-ed25519")
        folder = self.base / "forge-devices/project"
        self.assertEqual((folder / "device").stat().st_mode & 0o077, 0)
        config = (folder / "ssh_config").read_text()
        self.assertIn("StrictHostKeyChecking yes", config)
        self.assertIn("-W %h:%p hub", config)
        entry = json.loads(self.config.read_text())["repositories"]["project"]
        self.assertEqual(set(entry), {"primary", "fallback", "ssh", "fallback_ssh"})
        self.hosts["hub"] = ("10.0.0.1", "ssh-ed25519 " + "C" * 68)
        with self.assertRaisesRegex(ValueError, "host keys changed"):
            enroll.enroll(*self.args)
        self.assertEqual(len(self.posts), 5)

    def test_existing_configuration_blocks_registration(self):
        self.config.write_text(
            json.dumps(
                {
                    "repositories": {"project": {"primary": "existing"}},
                    "root": str(self.base),
                }
            )
        )
        with self.assertRaisesRegex(ValueError, "already configured"):
            enroll.enroll(*self.args)
        self.assertFalse(self.posts)

    def test_api_is_repository_scoped_and_read_only(self):
        pub = "ssh-ed25519 mock"
        record = {"title": "cache", "key": pub, "read_only": True}
        api = Mock(side_effect=[[], record, [record], [dict(record, read_only=False)]])
        self.assertEqual(register(api, "org/project", "cache", pub), "registered")
        self.assertEqual(api.call_args.args, ("repos/org/project/keys", record))
        self.assertEqual(
            register(api, "org/project", "cache", pub), "already registered"
        )
        with self.assertRaisesRegex(ValueError, "write access"):
            register(api, "org/project", "cache", pub)
