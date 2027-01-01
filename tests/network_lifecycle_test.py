"""Exercise onboarding and retirement with no host VPN or live services."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import network_hub as hub
import network_retire as retire
import network_setup as setup
import vpn_devices
import wireguard_link as link

PUB = "B" * 43 + "="
CFG = dict(interface="luwg0", hub="10.80.0.1", network="10.80.0.0/24",
           lan="192.168.1.5", vpn="", port=51820, mode="auto", peer=PUB)
HUB = dict(name="Home", role="hub", ip=CFG["hub"], seen=0)
CLIENT = dict(name="Laptop", role="peer", ip="10.80.0.2", seen=0)


class Enrollment(unittest.TestCase):
    @patch.object(hub, "networks", return_value=[])
    @patch.object(hub, "lan_addresses", return_value=[CFG["lan"]])
    def test_network_sizes(self, *_):
        for size in (16, 20, 24, 28, 30):
            cfg = hub.plan("Hub", CFG["lan"], "", f"10.80.0.0/{size}", 51820, 2)
            self.assertEqual(cfg["vpn"], "")
            self.assertEqual(cfg["hub"], CFG["hub"])
        with self.assertRaises(ValueError):
            hub.plan("Hub", CFG["lan"], "", "10.80.0.0/30", 51820, 3)

    def test_lan_only_does_not_request_a_public_endpoint(self):
        c = setup.settings(CFG)
        with self.assertRaises(ValueError):
            link.validate(dict(c, mode="vpn"))
        with (patch.object(link, "previous_state", return_value={}),
              patch.object(Path, "exists", return_value=True),
              patch.object(link, "resolve_public") as dns,
              patch.object(link, "reachable", return_value=True),
              patch.object(link, "run", side_effect=[
                  PUB, PUB+" 10.80.0.1/32", "dev luwg0", PUB+" 192.168.1.5:51820",
                  '[{"dev":"wifi","prefsrc":"192.168.1.3"}]', PUB+" 0", "", PUB+" 5"])):
            self.assertEqual(link.switch(c, {}), "lan")
            dns.assert_not_called()

    def test_dynamic_endpoints(self):
        for bad in ("-x", "host", "host.test:22", "a..org", "host.test\nPostUp", "100.64.0.1"):
            with self.assertRaises(ValueError):
                link.public_endpoint(bad)
        cfg = setup.settings(dict(CFG, vpn="vpn.example.org"))
        with patch.object(link.socket, "getaddrinfo") as dns:
            dns.return_value = [(None, None, None, None, ("192.168.1.10", 0))]
            with self.assertRaises(ValueError):
                link.resolve_public(cfg["vpn"])
            dns.return_value.append((None, None, None, None, ("8.8.8.8", 0)))
            self.assertEqual(link.resolve_public(cfg["vpn"]), "8.8.8.8")

    def test_inventory(self):
        def check(*rows, age=0):
            return vpn_devices.checked_inventory(CFG, dict(updated=int(time.time())-age, devices=list(rows)))
        self.assertEqual(len(check(HUB, CLIENT)), 2)
        for bad in ([CLIENT], [HUB,HUB], [HUB,dict(CLIENT,name="home")],
                    [HUB,dict(CLIENT,ip=HUB["ip"])], [HUB,dict(CLIENT,ip="127.0.0.1")]):
            with self.assertRaises(ValueError):
                check(*bad)
        with self.assertRaises(ValueError):
            check(HUB, age=300)

    def test_failed_export_does_not_enroll(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(setup, 'PROFILE', Path(tmp)/'compute.json'),
              patch.object(setup, 'profile', return_value=dict(CFG, local_hub=True)),
              patch.object(vpn_devices, 'devices', return_value=[HUB]),
              patch.object(vpn_devices, 'admin') as admin,
              patch("builtins.input", return_value="Laptop"), patch("builtins.print")):
            setup.save(Path(tmp)/'enrollment.json', CFG)
            req = Path(tmp)/"req"
            setup.save(req, dict(name="Laptop", public="A"*43+"="))
            with self.assertRaises(OSError):
                setup.approve(req, Path(tmp)/'missing'/'invite')
            admin.assert_not_called()
            dest = Path(tmp)/"invite"
            def competing_writer(data, action, *args):
                if action == "add":
                    dest.write_text("existing")
            admin.side_effect = competing_writer
            with self.assertRaises(FileExistsError):
                setup.approve(req, dest)
            self.assertEqual(dest.read_text(), "existing")
            self.assertEqual([c.args[1] for c in admin.call_args_list], ["add","remove"])
            self.assertEqual(admin.call_args_list[0].args[2:], admin.call_args_list[1].args[2:])


class Retirement(unittest.TestCase):
    def test_unmanaged_and_nonempty_refused(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(retire, "BASE", Path(tmp)):
            conf = Path(tmp)/"luwg0.conf"
            conf.write_text("[Interface]\nAddress = 10.80.0.1/32\n")
            with self.assertRaisesRegex(ValueError,"not owned"):
                retire.plan("hub", "luwg0", CFG["hub"])
            conf.write_text(hub.configuration(CFG, PUB)+"\n[Peer]\n")
            with self.assertRaisesRegex(ValueError,"Revoke all"):
                retire.plan("hub", "luwg0", CFG["hub"])
            self.assertTrue(conf.exists())

    def test_adopted_tunnel_is_never_stopped(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(setup, 'PROFILE', Path(tmp)/'compute.json'),
              patch('peer_access.grants',return_value=[]), patch.object(setup.sp, "run") as run,
              patch("builtins.print"), patch("builtins.input", side_effect=["no","wg1"])):
            data = dict(interface="wg1",hub=CFG["hub"],nodes={},adopted=True)
            setup.save(setup.PROFILE, data)
            with patch.object(setup, 'profile', return_value=data):
                setup.leave()
                self.assertTrue(setup.PROFILE.exists())
                setup.leave()
                self.assertFalse(setup.PROFILE.exists())
            run.assert_not_called()
            backup, = Path(tmp).glob("previous-network-*/compute.json")
            self.assertEqual(json.loads(backup.read_text()), data)

    def test_client_profile_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(retire, "BASE", Path(tmp)):
            (Path(tmp)/"linuxutilities.json").write_text(json.dumps(CFG))
            conf = Path(tmp)/"luwg0.conf"
            conf.write_text("[Interface]\n# LinuxUtilities managed client v1\n[Peer]\n"
                            f"PublicKey = {PUB}\nAllowedIPs = 0.0.0.0/0\n")
            with self.assertRaisesRegex(ValueError,"customized"):
                retire.plan("client", "luwg0", CFG["hub"])
            with self.assertRaisesRegex(ValueError,"changed"):
                retire.plan("client", "luwg0", "10.80.0.2")


if __name__ == "__main__":
    unittest.main()
