import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import infrastructure as infra


class Setup(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "forge.json"
        self.profile = self.root / "compute.json"
        self.enterContext(patch.multiple(infra.forge, CONFIG=self.config, BASE=self.root))
        self.enterContext(patch.object(infra.compute, "PROFILE", self.profile))
        self.data = dict(interface="demo", hub="10.8.0.1",
                         nodes={"hub":"10.8.0.1", "gitbox":"10.8.0.2"})
        self.nodes = [dict(alias="hub", ip="10.8.0.1", replica=True, repos=["team/one"]),
                      dict(alias="gitbox", ip="10.8.0.2", replica=False, repos=["team/one","team/two"])]

    def test_fresh_machine_and_dependency_plan(self):
        with patch.object(infra.compute, "discover", return_value=None), \
                patch.object(infra.shutil, "which", side_effect=lambda n: n in ("apt-get","git")), \
                patch.object(infra.sp, "run") as run:
            info = infra.snapshot(True)
            run.assert_not_called()
        self.assertEqual(info["install"], ["sudo","apt-get","install","iproute2","wireguard-tools","openssh-client"])
        self.assertFalse(info["nodes"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_ssh_on_refresh_or_bad_route(self):
        self.profile.write_text(json.dumps(self.data))
        with patch.object(infra.compute, "interfaces", return_value=["demo"]), \
                patch.object(infra.compute, "route") as route, \
                patch.object(infra.vpn_devices, "devices", return_value=[dict(name="new",ip="10.8.0.3")]), \
                patch.object(infra, "probe") as probe:
            self.assertEqual(len(infra.snapshot()["nodes"]),2)
            route.side_effect = ValueError()
            self.assertFalse(infra.snapshot(True)["nodes"])
            probe.assert_not_called()

    def test_discovery_never_connects_to_directory_only_hosts(self):
        self.profile.write_text(json.dumps(self.data))
        with patch.object(infra.compute,"interfaces",return_value=["demo"]), \
                patch.object(infra.compute,"route"), \
                patch.object(infra.vpn_devices,"devices",return_value=[dict(name="phone",ip="10.8.0.4")]), \
                patch.object(infra,"probe",side_effect=lambda d,a:dict(alias=a)) as probe:
            self.assertEqual([x["alias"] for x in infra.snapshot(True)["nodes"]],["gitbox","hub"])
            self.assertEqual(probe.call_count,2)

    def test_mismatched_address_and_unsafe_projects(self):
        with patch.object(infra.compute, "ssh", return_value=["ssh"]), patch.object(infra.sp,"run") as run:
            for ip, name in [("10.8.0.4","team/test"),("10.8.0.2","team/../repo")]:
                run.return_value = subprocess.CompletedProcess([],0,json.dumps(dict(ip=ip,replica=False,repos=[name])))
                self.assertNotIn("repos",infra.probe(self.data,"gitbox"))
            run.side_effect = subprocess.TimeoutExpired("ssh",18)
            self.assertNotIn("repos",infra.probe(self.data,"gitbox"))

    def test_registration_rechecks_pair(self):
        info = {"nodes":self.nodes}
        self.assertEqual(list(infra.pairs(info)),[("team/one","gitbox","hub")])
        with patch.object(infra,"snapshot",return_value={"nodes":[]}), patch.object(infra.sp,"run") as run:
            with self.assertRaises(ValueError):
                infra.register("team/one","gitbox","hub",info)
            run.assert_not_called()
        with patch.object(infra,"snapshot",return_value=info), patch.object(infra.sp,"run") as run:
            run.return_value = subprocess.CompletedProcess([],0,"","")
            infra.register("team/one","gitbox","hub",info)
            self.assertEqual(run.call_args.args[0][1:],["forge","register","--","team/one","gitbox","hub"])

    def test_clone_preserves_existing_directory_and_uses_pinned_key(self):
        self.config.write_text(json.dumps(dict(root=str(self.root),repositories={
            "one":dict(primary="ssh://git@10.8.0.2:2222/team/one.git")})))
        folder = self.root/"forge-devices/one"
        folder.mkdir(parents=True)
        (folder/"repository").write_text("team/one")
        (folder/"ssh_config").touch()
        with patch.object(infra.sp,"run") as run:
            run.return_value = subprocess.CompletedProcess([],0,"","")
            infra.clone("one",self.root)
            self.assertIn("StrictHostKeyChecking=yes",run.call_args.kwargs["env"]["GIT_SSH_COMMAND"])
            self.assertIn("remote.origin.pushurl=disabled://read-only",run.call_args.args[0])
            (self.root/"one").mkdir()
            with self.assertRaises(ValueError):
                infra.clone("one",self.root)
            self.assertEqual(run.call_count,1)

    @unittest.skipUnless(os.getenv("DISPLAY"), "requires a display")
    def test_panel_discovers_and_cancels_registration(self):
        from infrastructure_panel import Gtk, GLib, Panel

        def walk(w):
            yield w
            if isinstance(w,Gtk.Container):
                for child in w.get_children():
                    yield from walk(child)

        def wait(panel):
            deadline = time.monotonic()+5
            while not panel.refresh.get_sensitive():
                self.assertLess(time.monotonic(),deadline)
                GLib.MainContext.default().iteration(False)
                time.sleep(.002)

        def click(panel, label):
            next(w for w in walk(panel.box) if isinstance(w,Gtk.Button)
                 and w.get_label().startswith(label)).clicked()

        state = dict(machine="test",missing=[],install=[],network="demo",devices=[],caches={},sync=False,
                     nodes=[dict(node,status="Linked · unchecked") for node in self.nodes])
        with patch("infrastructure_panel.snapshot",return_value=state), \
                patch("infrastructure_panel.register") as register, patch.object(Panel,"confirm",return_value=False):
            panel = Panel()
            self.addCleanup(panel.win.destroy)
            wait(panel)
            click(panel,"Discover")
            wait(panel)
            click(panel,"Register read-only")
            register.assert_not_called()
