import base64
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vpn_directory as vpn
from types import SimpleNamespace


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.conf"
        self.cfg = dict(
            hub="10.20.0.1",
            interface="wg0",
            network="10.20.0.0/24",
            protected=["10.20.0.2"],
            name="hub",
        )
        self.key = base64.b64encode(b"A" * 32).decode()
        self.text = (
            "[Interface]\n# private data\n\n[Peer]\n# controller\nPublicKey = "
            + self.key
            + "\nAllowedIPs = 10.20.0.2/32\n"
        )
        self.path.write_text(self.text)

    @patch.object(vpn, "run", return_value="")
    @patch.object(vpn.subprocess, "run")
    def test_add_remove(self, call, run):
        args = SimpleNamespace(
            action="add",
            name="mobile",
            ip="10.20.0.3",
            key=base64.b64encode(b"B" * 32).decode(),
        )
        new = vpn.change(self.cfg, self.path, self.text, args)
        self.assertEqual(vpn.peers(new)[args.key], ("mobile", args.ip))
        with self.assertRaises(ValueError):
            vpn.change(self.cfg, self.path, new, args)
        args.action = "remove"
        args.key = None
        out = vpn.change(self.cfg, self.path, new, args)
        self.assertEqual(vpn.peers(out), vpn.peers(self.text))
        args.name = "controller"
        args.ip = "10.20.0.2"
        with self.assertRaises(ValueError):
            vpn.change(self.cfg, self.path, out, args)

    @patch.object(vpn, "run")
    def test_inventory(self, run):
        run.side_effect = [self.key + " 0", self.key + " 10.20.0.2/32"]
        data = vpn.inventory(self.cfg, self.text)
        page = vpn.render(data)
        self.assertNotIn(self.key, str(data))
        self.assertNotIn("private data", page)
        self.assertIn("Awaiting first handshake", page)
        self.assertIn("10.20.0.2", page)
