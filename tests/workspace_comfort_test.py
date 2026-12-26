import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ComfortTest(unittest.TestCase):
    def run_python(self, code):
        # The workspace uses GTK 3 and other tests import GTK 4.
        subprocess.run(["xvfb-run","-a",sys.executable, "-c", code], cwd=ROOT, check=True,
                       env=dict(os.environ, PYTHONPATH=str(ROOT/"scripts")+os.pathsep+os.getenv("PYTHONPATH","")))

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
b.tick()
assert not b.covers
b.remind()
b.until = time.monotonic()
with patch.object(Gtk.Window, "is_active", return_value=True):
    b.tick()
assert b.covers
b.until = 0
b.tick()
assert not b.covers and not b.popup
window.destroy()
""")

    def test_session_timer_survives_clients(self):
        # A private session bus keeps real login services and preferences untouched.
        import tempfile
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
