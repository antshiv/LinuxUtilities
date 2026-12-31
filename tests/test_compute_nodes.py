"""Offline tests. No sudo, network or system configuration changes."""

from pathlib import Path
import sys
import unittest
import tempfile
import json
from unittest.mock import Mock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compute_nodes as nodes
import wireguard_link as link

HUB = "10.20.0.1"
PEER = "A" * 43 + "="
PROFILE = {
    "interface": "testwg",
    "hub": HUB,
    "nodes": {"hub": HUB, "worker": "10.20.0.2"},
}
LINK = dict(
    interface="testwg",
    hub=HUB,
    peer=PEER,
    mode="auto",
    lan="192.168.1.7",
    vpn="1.1.1.1",
    port=51820,
)


class TestCompute(unittest.TestCase):
    def test_bootstrap_and_preservation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(nodes, "PROFILE", Path(tmp)/"compute.json"):
            detected = dict(PROFILE, nodes={})
            with patch.object(nodes, "discover", return_value=detected) as discover:
                self.assertEqual(nodes.profile(), detected)
                self.assertEqual(nodes.PROFILE.stat().st_mode & 0o777, 0o600)
                with self.assertRaises(FileExistsError):
                    nodes.save_profile(PROFILE)
                nodes.save_profile(PROFILE, replace=True)
                self.assertEqual(nodes.profile(), PROFILE)
                nodes.PROFILE.write_text("{broken")
                with self.assertRaises(ValueError):
                    nodes.profile()
                self.assertEqual(nodes.PROFILE.read_text(), "{broken")
                discover.assert_called_once()

    def test_only_dedicated_helper_route(self):
        state = Mock()
        state.stat.return_value.st_uid = 0
        state.read_text.return_value = json.dumps({"interface": "testwg"})
        links = '[{"ifname":"testwg","flags":["UP"]}]'
        with patch.object(nodes, "STATE", state), patch.object(nodes.sp, "check_output") as output:
            for routes in ("[]", '[{"dst":"10.20.0.0/24"}]', '[{"dst":"10.20.0.1"},{"dst":"10.20.0.2"}]'):
                output.side_effect = [links, routes]
                self.assertIsNone(nodes.discover())
            output.side_effect = [links, '[{"dst":"10.20.0.1"}]', '[{"dev":"testwg"}]']
            self.assertEqual(nodes.discover(), dict(PROFILE, nodes={}))
            state.stat.return_value.st_uid = 1000
            self.assertIsNone(nodes.discover())

    def test_validation(self):
        link.validate(LINK)
        for k, v in (
            ("interface", "../test"),
            ("interface", "--flag"),
            ("port", 0),
            ("peer", ""),
            ("vpn", HUB),
            ("mode", "bad"),
        ):
            with self.assertRaises(ValueError):
                link.validate(dict(LINK, **{k: v}))

    def test_endpoint_selection(self):
        self.assertEqual(link.choices("auto", False, "lan"), ["vpn"])
        self.assertEqual(link.choices("auto", True, None), ["lan", "vpn"])
        self.assertEqual(link.choices("auto", True, "vpn"), ["vpn", "lan"])
        self.assertEqual(link.choices("lan", False, None), ["lan"])

    @patch.object(link.time, "sleep")
    @patch.object(link, "reachable", return_value=False)
    @patch.object(link, "run")
    @patch.object(Path, "exists", return_value=True)
    def test_failed_vpn_restores_previous_endpoint(self, exists, run, probe, sleep):
        run.side_effect = [
            PEER,
            PEER + " " + HUB + "/32",
            "dev testwg",
            PEER + " 192.168.1.7:51820",
            '[{"gateway":"192.168.0.1"}]',
            "",
            "",
        ]
        with self.assertRaises(RuntimeError):
            link.switch(LINK)
        self.assertEqual(run.call_args_list[-2].args[-1], "1.1.1.1:51820")
        self.assertEqual(run.call_args.args[-1], "192.168.1.7:51820")

    @patch.object(Path, "exists", return_value=True)
    @patch.object(link, "run", return_value="unrelated")
    def test_peer_mismatch(self, run, exists):
        with self.assertRaises(ValueError):
            link.switch(LINK)
        self.assertEqual(run.call_count, 1)

    @patch.object(nodes.sp, "check_output", return_value='[{"dev":"wlan0"}]')
    def test_no_default_route_fallback(self, command):
        with self.assertRaises(ValueError):
            nodes.ssh(PROFILE, "worker")
        self.assertEqual(command.call_count, 1)

    @patch.object(nodes, "route")
    @patch.object(nodes.sp, "check_output")
    def test_loopback_only(self, config, route):
        config.return_value = "hostname 10.20.0.2\nproxyjump hub\n"
        cmd = nodes.forward(PROFILE, "worker", 11435, 11434)
        for opt in (
            "StrictHostKeyChecking=yes",
            "ForwardAgent=no",
            "BatchMode=yes",
            "ExitOnForwardFailure=yes",
            "127.0.0.1:11435:127.0.0.1:11434",
        ):
            self.assertIn(opt, cmd)
        self.assertTrue(any("HostName=" + HUB in part for part in cmd))
        with self.assertRaises(ValueError):
            nodes.forward(PROFILE, "worker", 22, 65536)
        for config.return_value in (
            "hostname example.org",
            "hostname 10.20.0.2\nproxyjump other",
        ):
            with self.assertRaises(ValueError):
                nodes.ssh(PROFILE, "worker")
