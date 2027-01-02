import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import voice_history as history


class HistoryTest(unittest.TestCase):
    def test_latest_ten_are_complete_and_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(15):
                folder = root / str(30 - i)
                folder.mkdir()
                path = folder / "transcript.txt"
                path.write_text(f"Test {i} — café\n")
                os.utime(path, (1000 + i, 1000 + i))
            (root / "empty").mkdir()
            (root / "empty/transcript.txt").write_text("  \n")
            (root / "bad").mkdir()
            (root / "bad/transcript.txt").write_bytes(b"\xff")
            (root / "linked").symlink_to(folder)
            (root / "file").mkdir()
            (root / "file/transcript.txt").symlink_to(path)
            self.assertEqual([note for _, note in history.recent(root)],
                             [f"Test {i} — café" for i in range(14, 4, -1)])
            self.assertFalse(history.recent(root / "missing"))

    def test_history_survives_reopen_and_tracks_edits_and_deletions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "notes"
            path = root / "first/transcript.txt"
            path.parent.mkdir(parents=True)
            path.write_text("Café 100%_ready")
            db = Path(tmp) / "private/index.sqlite3"
            index = history.Library(root, db)
            index.refresh()
            index.toggle("first")
            index.db.close()
            self.assertEqual(db.stat().st_mode & 0o777, 0o600)
            index = history.Library(root, db)
            self.addCleanup(index.db.close)
            self.assertEqual(len(index.find("CAFÉ 100%_", True)), 1)
            self.assertFalse(index.find("100%X"))
            path.write_text("Updated note")
            path.with_name("recording.wav").symlink_to(path)
            index.refresh()
            self.assertIsNone(index.audio("first"))
            self.assertFalse(index.find("café"))
            self.assertEqual(len(index.find("update", True)), 1)
            path.unlink()
            index.refresh()
            self.assertFalse(index.find())

    def test_copy_keeps_text_out_of_command_line(self):
        with patch.dict(os.environ, WAYLAND_DISPLAY=""), patch.object(subprocess, "run") as run:
            history.copy_text("private\ntext")
            self.assertEqual(run.call_args.args[0], ["xclip", "-selection", "clipboard", "-in"])
            self.assertEqual(run.call_args.kwargs["input"], b"private\ntext")

    def test_shortcuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp, XDG_DATA_HOME=tmp, XDG_RUNTIME_DIR=tmp, NO_AT_BRIDGE="1")
            env.pop("WAYLAND_DISPLAY", None)
            subprocess.run(["xvfb-run", "-a", "dbus-run-session", "--", sys.executable, "-c", """
import os, subprocess as sp, time
from pathlib import Path
def run(*args):
    return sp.check_output(args, text=True, timeout=5).strip()
for i in range(10):
    p = Path.home() / "VoiceNotes" / str(i) / "transcript.txt"
    p.parent.mkdir(parents=True)
    p.write_text("Synthetic " + str(i))
    os.utime(p, (1000+i, 1000+i))
for keys,expected in [(('Return',),9), (('Down','Return'),8), (('0','ctrl+c'),0), (('Escape',),0), (('ctrl+k','3','Return'),3), (('ctrl+f','4','Return'),4)]:
    app=sp.Popen(['./linuxutilities','transcripts'])
    try:
        win=run('xdotool','search','--sync','--onlyvisible','--name','^Transcript history$').splitlines()[-1]
        run('xdotool','windowfocus','--sync',win)
        run('xdotool','key','--delay','50',*keys)
        assert app.wait(timeout=4)==0
        assert run('xclip','-selection','clipboard','-out')=='Synthetic '+str(expected)
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=3)
for shortcut,mode in [('ctrl+e','transform'), ('ctrl+shift+a','annotate')]:
    app=sp.Popen(['./linuxutilities','transcripts'])
    try:
        win=run('xdotool','search','--sync','--onlyvisible','--name','^Transcript history$').splitlines()[-1]
        run('xdotool','windowfocus','--sync',win)
        run('xdotool','key','--delay','50','Down',shortcut)
        assert app.wait(timeout=5)==0
        studio=run('xdotool','search','--sync','--onlyvisible','--name','Voice Studio$').splitlines()[-1]
        pid=run('xdotool','getwindowpid',studio)
        args=Path('/proc',pid,'cmdline').read_bytes().split(bytes(1))
        assert mode.encode() in args and str(Path.home()/'VoiceNotes/8/transcript.txt').encode() in args
        run('xdotool','windowkill',studio)
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=3)
"""], env=env, cwd=ROOT, check=True, timeout=50)
