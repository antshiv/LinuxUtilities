"""Offline tests. No sudo, network or system configuration changes."""

from pathlib import Path
import sys
import unittest
import tempfile
import time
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
    def test_private_helper_directory(self):
        helper = Mock()
        helper.stat.side_effect = PermissionError()
        unit = Mock()
        service = unit.with_suffix.return_value
        service.stat.return_value.st_uid = 0
        service.read_text.return_value = f"[Service]\nExecStart={helper} check\n"
        with patch.object(link, "HELPER", helper), patch.object(link, "UNIT", unit):
            self.assertTrue(link.installed())
            service.stat.return_value.st_uid = 1000
            self.assertFalse(link.installed())
            service.stat.return_value.st_uid = 0
            service.read_text.return_value = "ExecStart=/other check"
            self.assertFalse(link.installed())

    def test_sync_hint_only_for_offline_legacy_state(self):
        state = dict(link="offline", checked=time.time())
        with (
            patch.object(nodes, "previous_state", return_value=state),
            patch.object(nodes, "route"),
            patch.object(nodes, "reachable", return_value=False) as probe,
        ):
            self.assertIn("wireguard sync", nodes.hub_status(PROFILE)[1])
            probe.return_value = True
            self.assertNotIn("wireguard sync", nodes.hub_status(PROFILE)[1])
            probe.return_value = False
            state["handshake"] = 0
            self.assertNotIn("wireguard sync", nodes.hub_status(PROFILE)[1])

    def test_sync_uses_isolated_upgrade(self):
        with patch.object(sys, "argv", ["compute_nodes.py", "sync"]), patch.object(
            nodes.os, "execvp", side_effect=SystemExit
        ) as execute, self.assertRaises(SystemExit):
            nodes.main()
        execute.assert_called_once_with("sudo", [
            "sudo", "/usr/bin/python3", "-I", str(Path(link.__file__).resolve()), "upgrade"
        ])

    def test_bootstrap_and_preservation(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(nodes, "PROFILE", Path(tmp) / "compute.json"),
        ):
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
        state.read_text.return_value = json.dumps(
            {"interface": "testwg", "checked": time.time()}
        )
        links = '[{"ifname":"testwg","flags":["UP"]}]'
        with (
            patch.object(nodes, "STATE", state),
            patch.object(nodes.sp, "check_output") as output,
        ):
            for routes in (
                "[]",
                '[{"dst":"10.20.0.0/24"}]',
                '[{"dst":"10.20.0.1"},{"dst":"10.20.0.2"}]',
            ):
                output.side_effect = [links, routes]
                self.assertIsNone(nodes.discover())
            output.side_effect = [links, '[{"dst":"10.20.0.1"}]', '[{"dev":"testwg"}]']
            self.assertEqual(nodes.discover(), dict(PROFILE, nodes={}))
            with patch.object(nodes.time, "time", return_value=time.time() + 120):
                self.assertIsNone(nodes.discover())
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


class RecoveryTests(unittest.TestCase):
    def test_socket_renewal_is_bounded(self):
        previous = {"failures": 2, "renewed": 0}
        with (
            patch.object(link, "run") as run,
            patch.object(Path, "read_text", return_value="[Interface]") as read,
        ):
            self.assertFalse(link.retry_socket(LINK, previous, 600, 550))
            self.assertFalse(link.retry_socket(LINK, {"failures": 1}, 600, 0))
            self.assertFalse(
                link.retry_socket(LINK, dict(previous, renewed=500), 600, 0)
            )
            for mode in ("off", "vpn", "lan"):
                self.assertFalse(
                    link.retry_socket(dict(LINK, mode=mode), previous, 600, 0)
                )
            read.return_value = "ListenPort = 51820"
            self.assertFalse(link.retry_socket(LINK, previous, 600, 0))
            read.return_value = "[Interface]"
            self.assertTrue(link.retry_socket(LINK, previous, 600, 0))
            run.assert_called_once_with("wg", "set", "testwg", "listen-port", "0")

    def test_automatic_recovery_same_ip(self):
        health = {}
        with (
            patch.object(
                link,
                "previous_state",
                return_value={
                    "failures": 1,
                    "network": "192.168.1.2",
                    "uplink": "wifi",
                },
            ),
            patch.object(Path, "exists", return_value=True),
            patch.object(link, "reachable", return_value=True),
            patch.object(link, "run") as run,
        ):
            run.side_effect = [
                PEER,
                PEER + " " + HUB + "/32",
                "dev testwg",
                PEER + " 192.168.1.7:51820",
                '[{"dev":"wifi","prefsrc":"192.168.1.2"}]',
                PEER + " 0",
                "",
                PEER + " 1234",
            ]
            self.assertEqual(link.switch(LINK, health), "lan")
            self.assertEqual(health["failures"], 0)
            self.assertEqual(health["handshake"], 1234)
            self.assertEqual(run.call_args_list[-2].args[-1], "192.168.1.7:51820")

    def test_off_never_reconnects(self):
        with patch.object(link, "run") as run:
            self.assertEqual(link.switch(dict(LINK, mode="off"), {}), "off")
            run.assert_called_once_with("systemctl", "stop", "wg-quick@testwg.service")

    def test_both_services_unreachable_can_renew_despite_handshake(self):
        with (
            patch.object(link, "run") as run,
            patch.object(Path, "read_text", return_value="[Interface]"),
        ):
            previous = {"failures": 3, "directory": True}
            self.assertFalse(link.retry_socket(LINK, previous, 500, 490))
            previous["directory"] = False
            self.assertTrue(link.retry_socket(LINK, previous, 500, 490))
            run.assert_called_once_with("wg", "set", "testwg", "listen-port", "0")

    @patch.object(nodes, "previous_state", return_value={"mode": "off"})
    @patch.object(nodes, "reachable")
    def test_disabled_skip(self, probe, state):
        self.assertFalse(nodes.hub_status(PROFILE)[0])
        probe.assert_not_called()
