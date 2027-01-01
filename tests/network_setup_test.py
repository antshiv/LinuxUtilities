"""Exercise pairing without root, a listening service or changes to the VPN."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import network_setup as setup

DATA = {
    "interface": "testmesh99",
    "hub": "10.20.0.1",
    "nodes": {"lab": "10.20.0.1", "server": "10.20.0.2"},
}
REQ = {"name": "Laptop", "public": "A" * 43 + "="}
CFG = dict(
    **DATA,
    peer="B" * 43 + "=",
    lan="192.168.22.1",
    vpn="1.1.1.1",
    port=51820,
    network="10.20.0.0/24",
    private="omit",
)
ROWS = [{"name": "server", "ip": "10.20.0.2"}]


class Pairing(unittest.TestCase):
    def test_invite(self):
        inv = setup.invitation(DATA, CFG, REQ, ROWS)
        self.assertEqual(inv["address"], "10.20.0.3")
        self.assertNotIn("private", inv)
        self.assertNotIn("nodes", inv)
        for field, value in [("name", "SERVER"), ("name", "x\n"), ("public", "bad")]:
            with self.assertRaises(ValueError):
                setup.invitation(DATA, CFG, dict(REQ, **{field: value}), ROWS)
        with self.assertRaises(ValueError):
            setup.settings(dict(CFG, interface="wg0\nPostUp=bad"))

    @patch(
        "network_setup.sp.check_output",
        side_effect=[
            b'[{"ifname":"wg0"}]',
            b'[{"dst":"default"},{"dst":"10.1.1.1"},{"dst":"10.2.0.0/16"}]',
        ],
    )
    def test_discovery(self, _):
        self.assertEqual(setup.discover(), [("wg0", "10.1.1.1")])

    @unittest.skipUnless(shutil.which("wg"), "requires WireGuard tools")
    def test_join(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            profile = folder / "profile"
            key = folder / "local"
            conf = folder / "test.conf"
            run = subprocess.run

            def fake(cmd, **kw):
                if cmd[0] != "sudo":
                    return run(cmd, **kw)
                if cmd[1] == "sh":
                    return run([*cmd[1:-1], str(conf)], **kw)
                if cmd[1] == "/usr/bin/python3":
                    self.assertEqual(
                        json.loads(Path(cmd[-1]).read_text()), setup.settings(CFG)
                    )
                return subprocess.CompletedProcess(cmd, 0)

            with (
                patch.object(setup, "PROFILE", profile),
                patch.object(setup, "KEY", key),
                patch.object(setup.link, "HELPER", folder / "helper"),
                patch.object(setup.sp, "run", fake),
                patch("builtins.input", return_value="INSTALL"),
                patch("builtins.print"),
            ):
                req = setup.request("Laptop")
                inv = setup.invitation(DATA, CFG, req, ROWS)
                self.assertNotIn(key.read_text().strip(), json.dumps(inv))
                with self.assertRaises(ValueError):
                    setup.check_invite(dict(inv, public=REQ["public"]))
                path = folder / "invite"
                inv["nodes"] = {"untrusted": "10.20.0.2"}
                setup.save(path, inv)
                setup.join(path)
                self.assertEqual(setup.read(profile), dict(DATA, nodes={}, managed="client"))
                self.assertEqual(conf.stat().st_mode & 0o777, 0o600)
                self.assertIn("AllowedIPs = 10.20.0.1/32", conf.read_text())
                self.assertFalse(key.exists())
