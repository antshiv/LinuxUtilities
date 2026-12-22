#!/usr/bin/python3
import datetime as dt
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import day_notes as n


class NotesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = n.Gtk.Application(application_id="org.example.NotesTest", flags=n.Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register(None)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        notes = patch.object(n, "NOTES", Path(folder.name)/"notes")
        notes.start()
        self.addCleanup(notes.stop)
        self.pad = n.Pad(self.app)
        self.addCleanup(self.pad.destroy)
        self.pad.open_day(dt.date(2026,12,21))

    def test_daily_drafts(self):
        w = self.pad
        w.buf.set_text("First day")
        first = w.path
        w.new_draft()
        self.assertEqual(first.read_text(),"First day")
        self.assertEqual(first.stat().st_mode & 0o777,0o600)
        w.buf.set_text("Draft")
        second = w.path
        w.open_day(dt.date(2026,12,22))
        self.assertEqual(second.read_text(),"Draft")
        self.assertEqual(w.buf.get_char_count(),0)
        w.open_day(dt.date(2026,12,21))
        self.assertEqual(w.saved,"First day")
        w.drafts.set_active(1)
        self.assertEqual(w.saved,"Draft")

    def test_preserve_external_edits(self):
        w = self.pad
        w.buf.set_text("initial")
        w.flush()
        first = w.path
        first.write_text("external")
        w.buf.set_text("my edit")
        w.flush()
        self.assertEqual(first.read_text(),"external")
        self.assertEqual(w.path.read_text(),"my edit")

    def test_transcript_insert(self):
        w = self.pad
        w.buf.set_text("before after")
        w.buf.place_cursor(w.buf.get_iter_at_offset(7))
        proc = Mock(pid=10)
        proc.poll.return_value = 0
        with patch.object(n,"recorder",return_value=proc), patch.object(n.GLib,"timeout_add",return_value=0):
            w.dictate()
            w.capture = n.NOTES
            (w.capture/"transcript.txt").write_text("dictation")
            w.dictate()
            w.poll()
            self.assertEqual(w.path.read_text(),"before dictation after")

if __name__ == "__main__":
    unittest.main()
