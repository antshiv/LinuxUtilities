"""Read-only mocks for routing, stale targets and the Terminator send guard."""
from pathlib import Path
import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import workspace_live as live
import voice_desktop


class Routes(unittest.TestCase):
    def test_voice_workspace_is_not_legacy_window(self):
        parse = voice_desktop.parse_command
        self.assertEqual(parse("Workspace two, pane three"), ("visit", (2,1,1,3)))
        self.assertEqual(parse("Go to workspace nine window two tab three pane four"), ("visit",(9,2,3,4)))
        self.assertEqual(parse("Open command center"), ("center",()))
        self.assertIsNone(parse("workspace zero pane five"))
        self.assertIsNone(parse("workspace two pane one and run echo hi"))

    def test_route_requires_unique_match(self):
        row = dict(workspace=2, window=1, tab=2, number=4)
        self.assertEqual(live.locate([row], 2,1,2,4), row)
        for rows in ([], [row, row]):
            with self.assertRaises(ValueError):
                live.locate(rows, 2,1,2,4)

    def test_focus_failure_releases_escape(self):
        with patch.object(live, "awesome", return_value="OK") as wm:
            with self.assertRaises(RuntimeError):
                live.visit(dict(xid=12, node=Mock(grab_focus=lambda:False),book=None), 20, True)
            self.assertIn("lu_visit(true)", wm.call_args.args[0])

    def test_missing_accessibility_socket_keeps_bridge_and_windows(self):
        wins = {i: dict(xid=i, workspace=1, screen=1, owner=42) for i in (7, 8)}
        bus = Mock()
        bus.list_names.return_value = [live.IFACE + ".p42"]
        api = Mock()
        api.List.return_value = '[{"xid":7,"uid":"a","tab":1,"number":1}]'
        with patch.object(live, "windows", return_value=wins), \
             patch.object(live.dbus, "SessionBus", return_value=bus), \
             patch.object(live.dbus, "Interface", return_value=api), \
             patch.dict(live.os.environ, AT_SPI_BUS_ADDRESS="unix:path=/dev/null/missing"), \
             patch.object(live.Atspi, "get_desktop") as desktop:
            warnings = []
            rows = live.snapshot(warnings=warnings)
            desktop.assert_not_called()
            self.assertTrue(warnings)
            self.assertEqual(rows[0]["uid"], "a")
            self.assertEqual(rows[1]["status"], "Window")
            self.assertFalse(rows[1]["allowed"])

    def test_ambiguous_titles_do_not_map(self):
        app = Mock(get_name=lambda:"terminator", get_process_id=lambda:42)
        frame = Mock(get_role_name=lambda:"frame", get_name=lambda:"bash")
        with patch.object(live.Atspi, "get_desktop"), patch.object(live,"children",side_effect=[[app],[frame,frame]]):
            self.assertEqual(list(live.legacy({5:dict(title="bash",owner=42,xid=5)},set())), [])


class PluginLifecycle(unittest.TestCase):
    def test_reloading_live_panes_keeps_terminator_alive(self):
        # libdbus can exit the entire process when GLib dispatches the disconnect.
        # Exercise real plugin unloads on a private session bus in a GTK3 child.
        subprocess.run(["dbus-run-session", "--", sys.executable, "-c", """
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib
from terminator_plugins.linuxutilities_live import LinuxUtilitiesLive

for _ in range(2):
    plugin = LinuxUtilitiesLive()
    plugin.unload()
    loop = GLib.MainLoop()
    GLib.idle_add(loop.quit)
    loop.run()
"""], check=True, cwd=ROOT, timeout=15, env=dict(os.environ, NO_AT_BRIDGE="1"))


class Delivery(unittest.TestCase):
    def test_one_command_only(self):
        # Use a subprocess to avoid mixing Terminator's GTK3 with GTK4 test modules.
        subprocess.run([sys.executable, "-c", """
from types import SimpleNamespace
from unittest.mock import Mock
import gi
gi.require_version('Gtk','3.0')
from terminator_plugins import linuxutilities_live as plugin
term = Mock()
term.uuid.urn = "test"
win = Mock()
win.get_window.return_value.get_xid.return_value = 11
plugin.panes = lambda:[(win, None, 1, 1, term)]
bridge = SimpleNamespace(allowed=set())
def send(xid, command):
    return plugin.Bridge.Action(bridge, 'test','send',xid,command)
for allowed, status, xid, text in [(False,'Shell',11,'pwd'),(True,'ssh',11,'pwd'),
                                   (True,'Shell',12,'pwd'),(True,'Shell',11,'pwd\\nwhoami')]:
    bridge.allowed = {'test'} if allowed else set()
    plugin.state = lambda t: (status, 20)
    try:
        send(xid,text)
    except ValueError:
        continue
    raise AssertionError('unsafe dispatch')
term.vte.feed_child.assert_not_called()
assert send(11,'pwd') == 'OK'
term.vte.feed_child.assert_called_once_with(b'pwd\\r')
assert not bridge.allowed
"""], check=True, cwd=ROOT)
