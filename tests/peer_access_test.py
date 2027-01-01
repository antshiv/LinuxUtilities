"""Peer authorization, setup and recovery tests without modifying the host network."""
import ipaddress
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import network_hub as hub
import network_setup as pairing
import peer_access as access
import wireguard_link as link

DATA = dict(hub="10.20.0.1", interface="wgtest", nodes={})
PEER = dict(ip="10.20.0.2", name="worker", role="peer", seen=0)
GRANT = dict(**DATA, **PEER, hub_alias="central", peer_alias="worker", service="gitea", port=13300)


class Hub(unittest.TestCase):
    @patch.object(hub, "lan_addresses", return_value=["192.168.2.3"])
    @patch.object(hub, "networks", return_value=[ipaddress.IPv4Network("10.77.0.0/24")])
    def test_selection(self, *_):
        self.assertEqual(hub.suggest(), "10.78.0.0/24")
        inputs = dict(name="Home", lan="192.168.2.3", vpn="8.8.8.8", network=hub.suggest(),
                      port=51820, count=4)
        cfg = hub.plan(**inputs)
        self.assertEqual(cfg["hub"], "10.78.0.1")
        for bad in (dict(name="bad\nPostUp"), dict(lan="192.168.2.4"), dict(vpn="100.64.0.1"),
                    dict(port=0), dict(count=255), dict(network="10.77.0.0/24"),
                    dict(network="8.8.8.0/24"), dict(network="0.0.0.0/0")):
            with self.assertRaises(ValueError):
                hub.plan(**{**inputs, **bad})

    def test_firewall_and_config(self):
        cfg = dict(hub=DATA["hub"], port=51820)
        default = hub.firewall(cfg, False)
        self.assertIn("8787", default)
        self.assertNotIn("22,", default)
        self.assertIn("22,", hub.firewall(cfg, True))
        self.assertIn('oifname "luwg0" drop', default)
        text = hub.configuration(cfg, "B"*43 + "=")
        self.assertIn("/32", text)
        self.assertNotIn("0.0.0.0/0", text)
        self.assertNotIn("PostUp", text)
        with self.assertRaises(ValueError):
            hub.configuration(cfg, "bad\nPostUp = command")

    def test_existing_hub_protected(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(hub, "CONF", Path(tmp)/"old"),
              patch.object(hub.os, "geteuid", return_value=0),
              patch.object(hub.shutil, "which", return_value="ok"),
              patch.object(hub.sp, "run") as run):
            hub.CONF.write_text("existing")
            with self.assertRaisesRegex(ValueError, "Existing"):
                hub.install({}, False)
            self.assertEqual(hub.CONF.read_text(), "existing")
            run.assert_not_called()

    def test_directory_without_ssh(self):
        key = "C"*43 + "="
        cfg = dict(**DATA, peer=key, lan="192.168.2.3", vpn="8.8.8.8",
                   port=51820, mode="auto", directory_probe=True)
        state = {}
        with (patch.object(link, "previous_state", return_value={}),
              patch.object(Path, "exists", return_value=True),
              patch.object(link, "reachable", return_value=True) as probe,
              patch.object(link, "run", side_effect=[
                  key, key+" 10.20.0.1/32", "dev wgtest", key+" 192.168.2.3:51820",
                  '[{"dev":"wifi","prefsrc":"192.168.2.4"}]',key+" 0","",key+" 123"]) as run):
            self.assertEqual(link.switch(cfg, state), "lan")
            self.assertTrue(state["directory_probe"])
            probe.assert_called_once_with(cfg, 8787)
            self.assertTrue(pairing.settings(cfg)["directory_probe"])


class PeerAccess(unittest.TestCase):
    def test_directory_binding(self):
        access.check_peer(DATA, [PEER], "worker", PEER["ip"], set())
        for rows in ([], [dict(PEER, role="hub")], [dict(PEER, name="other")],
                     [dict(PEER, ip="10.20.0.4")], [PEER, PEER]):
            with self.assertRaises(ValueError):
                access.check_peer(DATA, rows, "worker", PEER["ip"], set())
        for ip in ("127.0.0.1", DATA["hub"], "10.20.0.3", "10.21.0.1", "8.8.8.8"):
            with self.assertRaises(ValueError):
                access.check_peer(DATA, [dict(PEER, ip=ip)], "worker", ip, {"10.20.0.3"})

    def test_known_aliases_exclude_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)/"config"
            cfg.write_text("Host first second # comment\nHost * !excluded\nHost *.example\n")
            self.assertEqual(access.known_aliases(cfg), ["first","second"])
        for bad in ("-o", "x;echo", "bad host", "*"):
            with self.assertRaises(ValueError):
                access.identity(bad)

    @patch.object(access.sp, "check_output", return_value="hostname host\nuser user\nport 22\nidentityfile ~/.ssh/key\n")
    def test_restricted_transport(self, _):
        argv = access.command(GRANT, "gitea")
        self.assertIn("127.0.0.1:13300:10.20.0.2:3300", argv)
        self.assertIn("StrictHostKeyChecking=yes", argv)
        self.assertIn("ForwardAgent=no", argv)
        self.assertIn("-B wgtest -W %h:%p 10.20.0.1", " ".join(argv))
        self.assertIn("127.0.0.1:13300:127.0.0.1:11434", access.command(GRANT,"cke"))
        self.assertNotIn("-L", access.command(GRANT, "sftp"))
        self.assertNotIn("-L", access.command(GRANT, "ssh"))

    def test_browser_is_scoped(self):
        with (patch.object(access, "verified"), patch.object(access, "ready", return_value=True),
              patch.object(access, "state", return_value="active"),
              patch.object(access.shutil, "which", return_value="/usr/bin/chromium")):
            argv = access.browser(GRANT, "/team/repo/pulls/7")
            self.assertIn("--host-resolver-rules=MAP 10.20.0.2:3300 127.0.0.1:13300", argv)
            self.assertEqual(argv[-1], "http://10.20.0.2:3300/team/repo/pulls/7")
            for bad in ("https://elsewhere", "//elsewhere", "/\\elsewhere"):
                with self.assertRaises(ValueError):
                    access.browser(GRANT, bad)

    def test_enable_revoke(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(access, "STORE", Path(tmp)/"store"),
              patch.object(access, "UNITS", Path(tmp)/"units"),
              patch.object(access, "verified"), patch.object(access, "command"),
              patch.object(access, "ctl") as ctl):
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                grant = dict(GRANT, port=sock.getsockname()[1])
                with self.assertRaises(OSError):
                    access.enable(grant)
            access.enable(grant)
            self.assertEqual(access.grants(), [grant])
            k = access.key(grant["ip"], grant["service"])
            path = access.UNITS / access.unit(k)
            self.assertIn("Restart=on-failure", path.read_text())
            with self.assertRaises(ValueError):
                access.enable(grant)
            access.revoke(k)
            self.assertFalse(path.exists())
            self.assertEqual(access.grants(), [])
            self.assertTrue(any(c.args[:2] == ("disable", "--now") for c in ctl.call_args_list))
            with self.assertRaises(ValueError):
                access.revoke("../other")

    def test_profile_mismatch(self):
        with patch.object(access, "profile", return_value=dict(DATA, interface="different")):
            with self.assertRaises(ValueError):
                access.verified(GRANT)


if __name__ == "__main__":
    unittest.main()
