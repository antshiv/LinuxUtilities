import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ComfortTest(unittest.TestCase):
    def run_python(self, code):
        # The workspace uses GTK 3 and other tests import GTK 4.
        with tempfile.TemporaryDirectory() as runtime:
            subprocess.run(["xvfb-run","-a",sys.executable, "-c", code], cwd=ROOT, check=True,
                           env=dict(os.environ, XDG_RUNTIME_DIR=runtime, NO_AT_BRIDGE="1",
                                    PYTHONPATH=str(ROOT/"scripts")+os.pathsep+os.getenv("PYTHONPATH","")))

    def test_break_clock_and_cancel(self):
        self.run_python("""
from workspace_breaks import Clock, Breaks, Gtk
from unittest.mock import patch
import time
timer = Clock(0)
for t in range(1,1200):
    assert not timer.tick(t,20)
assert timer.tick(1200,20)
assert timer.tick(1201,20)
assert timer.tick(3600,20)
assert timer.elapsed == 3600
assert not timer.tick(3800,0)
window = Gtk.Window()
with patch("workspace_breaks.PREFS") as file:
    file.read_text.return_value="{}"
    b = Breaks(lambda text: None)
b.dark = True
b.clock.elapsed = 525
b.test()
assert not b.auto_dark
b.finish()
assert b.clock.elapsed == 525
assert b.status_text(time.monotonic()) == "Break in 11:15"
b.minutes = 0
assert b.status_text(time.monotonic()) == "Breaks off"
b.minutes = 20
b.remind()
assert 9 <= b.until-time.monotonic() <= 10
b.finish(300)
assert b.clock.snooze == 300 and not b.covers
b.remind()
b.until = 0
with patch.object(Gtk.Window, "is_active", return_value=False):
    b.tick()
assert b.pending and b.popup and not b.covers
assert b.until - time.monotonic() > 9
with patch.object(Gtk.Window, "is_active", return_value=True):
    b.tick()
    assert not b.pending and b.until - time.monotonic() > 9
    b.until = time.monotonic()
    b.tick()
assert b.covers
b.until = 0
b.tick()
assert not b.covers and not b.popup
window.destroy()
""")

    def test_voice_overlay_defers_due_and_interrupted_breaks(self):
        self.run_python("""
import os, tempfile, subprocess, sys, time
from pathlib import Path
from unittest.mock import patch
import workspace_breaks as wb
with tempfile.TemporaryDirectory() as tmp, patch.object(wb, 'VOICE_LOCK', Path(tmp)/'cke-voice-overlay.lock'), patch.object(wb, 'PREFS', Path(tmp)/'prefs'):
    b = wb.Breaks(lambda text: None)
    wb.GLib.source_remove(b.timer)
    b.mode, b.dark = 'adaptive', True
    b.monitor.read = lambda now: 1800
    b.clock.elapsed = 1200
    def interrupt():
        # Real GTK keyboard grab on Xvfb, no microphone or transcript.
        preview = subprocess.Popen([sys.executable, 'scripts/voice_overlay.py', 'preview'],
            env=dict(os.environ, XDG_RUNTIME_DIR=tmp, NO_AT_BRIDGE='1'))
        try:
            for _ in range(100):
                if wb.voice_active():
                    break
                time.sleep(.03)
            time.sleep(.35)
            assert preview.poll() is None and wb.voice_active()
            b.tick()
            assert b.last_status == 'Break pending' and b.clock.elapsed >= 1200
            assert not b.popup and not b.covers
        finally:
            preview.terminate()
            preview.wait(timeout=5)
        assert not wb.voice_active()
        b.tick()
        assert b.pending and not b.popup
        b.last_voice -= 2.1
        b.tick()
        assert b.popup and not b.pending and 9 < b.until-time.monotonic() <= 10
    interrupt()
    b.until = time.monotonic()
    interrupt()
    b.finish(300)
    assert b.clock.snooze == 300 and not b.pending
""")

    def test_dictation_starting_during_break_publish(self):
        self.run_python("""
from unittest.mock import patch
import workspace_breaks as wb
import time
with patch('workspace_breaks.PREFS') as prefs, patch.object(wb, 'voice_active') as busy:
    prefs.read_text.return_value = '{}'
    busy.return_value = False
    b = wb.Breaks(lambda _: None)
    wb.GLib.source_remove(b.timer)
    b.clock.elapsed = 1200
    busy.side_effect = [False, True]
    b.tick()
    assert b.pending and not b.popup and not b.covers
    busy.side_effect = None
    b.dark, b.last_voice = True, -100
    b.tick()
    assert b.popup
    b.until = time.monotonic()
    busy.side_effect = [False, True]
    with patch.object(wb.Gtk.Window, 'is_active', return_value=True):
        b.tick()
    assert b.pending and not b.popup and not b.covers
""")

    def test_obscured_break_waits_for_visibility(self):
        self.run_python("""
from workspace_breaks import Breaks, GLib, Gtk, Gdk
from unittest.mock import patch, Mock
import time
with patch('workspace_breaks.PREFS') as prefs, patch('workspace_breaks.voice_active',return_value=False):
    prefs.read_text.return_value = '{}'
    b = Breaks(lambda text: None)
    GLib.source_remove(b.timer)
    b.clock.elapsed = 1200
    b.tick()
    b.visibility(b.popup,Mock(state=Gdk.VisibilityState.FULLY_OBSCURED))
    b.until = 0
    b.tick()
    assert b.pending and b.popup and not b.covers
    b.visibility(b.popup,Mock(state=Gdk.VisibilityState.UNOBSCURED))
    b.tick()
    assert not b.pending and b.until - time.monotonic() > 29
    b.finish()
""")

    def test_unanswered_reminder_rearms_on_input(self):
        self.run_python("""
from workspace_breaks import Breaks, GLib
from unittest.mock import patch
with patch("workspace_breaks.PREFS") as prefs, patch("workspace_breaks.voice_active", return_value=False):
    prefs.read_text.return_value='{"minutes":20,"dark":true,"voice":false}'
    b = Breaks(lambda text: None)
    b.clock.elapsed = 1200
    b.remind()
    b.obscured = True
    b.shown_at -= 10.2
    with patch.object(b.monitor, "read", return_value=15):
        b.tick()
        assert not b.popup and not b.covers and b.resting_since == 15
        b.clock.last -= 1800
        b.tick()
        assert not b.popup and b.clock.elapsed == 0
    with patch.object(b.monitor, "read", return_value=0):
        b.tick()
        assert b.resting_since is None and b.clock.elapsed == 0
    b.remind()
    b.shown_at -= 11
    with patch.object(b.monitor, "read", return_value=None):
        b.tick()
        assert not b.popup and not b.covers and b.resting_since is None
    GLib.source_remove(b.timer)
""")

    def test_idle_modes(self):
        self.run_python("""
from workspace_breaks import Clock, Breaks, GLib
from unittest.mock import patch
c = Clock(0)
assert c.tick(1200, 20, 'continuous', 1200)
c = Clock(0)
c.tick(599, 20, 'active', 599)
assert not c.away and c.elapsed == 599
assert not c.tick(600, 20, 'active', 600)
assert not c.tick(2400, 20, 'active', 2400)
assert c.away and c.elapsed == 600
c.tick(2401, 20, 'active', 0)
assert not c.away and c.elapsed == 600
assert c.tick(3001, 20, 'active', 0)
c.snooze = 300
assert not c.tick(3002, 20, 'adaptive', 120, 120)
assert c.away and c.snooze == c.elapsed == 0
assert not c.tick(9000, 20, 'adaptive', 6000, 120)
c.tick(9001, 20, 'adaptive', 0, 120)
assert not c.away and c.elapsed == 0
assert c.tick(10201, 20, 'adaptive', 0, 120)
with patch('workspace_breaks.PREFS') as prefs:
    prefs.read_text.return_value='{"minutes":20,"dark":true,"voice":false}'
    b = Breaks(lambda text: None)
    assert b.mode == 'continuous'
    b.mode = 'active'
    b.remind()
    with patch.object(b.monitor, 'read', return_value=700):
        b.tick()
        assert not b.popup and not b.covers
        assert b.last_status.startswith('Paused')
        b.mode = 'adaptive'
        b.tick()
        assert b.last_status.startswith('Ready')
    with patch.object(b.monitor, 'read', return_value=None):
        b.tick()
        assert b.last_status.startswith('No idle data')
    GLib.source_remove(b.timer)
""")

    def test_break_preferences_dialog(self):
        self.run_python("""
import tempfile
from pathlib import Path
from unittest.mock import patch
from workspace_breaks import Gtk, GLib, Breaks
def widgets(container):
    for child in container.get_children():
        yield child
        if isinstance(child, Gtk.Container):
            yield from widgets(child)
with tempfile.TemporaryDirectory() as tmp, patch('workspace_breaks.PREFS', Path(tmp)/'settings.json'):
    b = Breaks(lambda text: None)
    def choose():
        items = list(widgets(b.dialog))
        delay = [w for w in items if isinstance(w, Gtk.ComboBoxText)][1]
        assert not delay.is_sensitive()
        next(w for w in items if isinstance(w, Gtk.RadioButton) and w.get_label()=='Adaptive').clicked()
        assert delay.is_sensitive() and delay.set_active_id('5')
        b.dialog.response(Gtk.ResponseType.OK)
        return False
    GLib.timeout_add(1500, lambda: b.dialog.response(Gtk.ResponseType.CANCEL))
    GLib.idle_add(choose)
    b.settings()
    saved = Breaks(lambda text: None)
    assert (saved.mode, saved.delay, saved.minutes)==('adaptive',5,20)
""")

    def test_session_timer_survives_clients(self):
        # A private session bus keeps real login services and preferences untouched.
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp,
                       XDG_RUNTIME_DIR=tmp, NO_AT_BRIDGE="1")
            env.pop("AT_SPI_BUS_ADDRESS",None)
            subprocess.run(["xvfb-run","-a","dbus-run-session","--",sys.executable,"-c", """
import dbus, subprocess, time
bus = dbus.SessionBus()
name = 'org.linuxutilities.Breaks'
def command(action):
    return subprocess.check_output(['./linuxutilities','breaks',action],text=True).strip()
command('start')
owner = bus.get_name_owner(name)
first = command('status')
assert first.startswith('Break in ')
time.sleep(1.1)
command('start')
assert bus.get_name_owner(name) == owner
assert command('status') != first
command('test')
assert command('status') == 'Test reminder'
command('restart')
assert command('status') == 'Break in 20:00'
"""],cwd=ROOT,env=env,check=True,timeout=22)

    def test_only_confirmed_replies_mark_ready(self):
        self.run_python("""
from workspace_agents import reply_state
from unittest.mock import patch
import time
request = dict(id='voice-test', created_ns=time.time_ns(), delivery='enter_sent')
assert reply_state(None) == ('No summary', None)
with patch('workspace_agents.completed_summary',return_value=None):
    assert reply_state(request) == ('Awaiting reply',None)
with patch('workspace_agents.completed_summary',return_value=('done','hash')):
    assert reply_state(request) == ('Summary ready','voice-test')
with patch('workspace_agents.completed_summary',side_effect=ValueError):
    assert reply_state(request) == ('Check reply',None)
""")

    def test_voice_accessibility(self):
        self.run_python("""
from voice_desktop import parse_command
assert parse_command("read agent status") == ("speak_agents",())
assert parse_command("rest my eyes") == ("eye_break",())
assert parse_command("rest my eyes and run this") is None
""")
