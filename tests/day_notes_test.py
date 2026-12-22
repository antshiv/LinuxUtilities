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

    def test_preview_and_outline(self):
        w = self.pad
        w.format.set_active_id("md")
        text = "# Plan\n## Work\n- [x] **Test** a `build`\n<example>"
        w.buf.set_text(text)
        w.views["Split"].set_active(True)
        view = w.preview.get_buffer()
        self.assertEqual(view.get_text(*view.get_bounds(), True), "Plan\nWork\n☑  Test a build\n<example>")
        self.assertEqual(len(w.outline.get_children()), 2)
        w.outline.get_children()[1].clicked()
        self.assertEqual(w.buf.get_iter_at_mark(w.buf.get_insert()).get_line(), 1)
        w.flush()
        self.assertEqual(w.path.read_text(), text)
        w.views["Preview"].set_active(True)
        self.assertFalse(w.edit_scroll.get_visible())

    def test_tab_switch_and_undo(self):
        w = self.pad
        w.buf.set_text("Original")
        first = w.path
        w.new_draft()
        w.buf.set_text("Other")
        second = w.path
        w.navigate(first)
        self.assertEqual(w.saved, "Original")
        if n.GtkSource:
            self.assertFalse(w.buf.can_undo())
        w.close_tab(first)
        self.assertEqual(w.path, second)
        self.assertEqual(first.read_text(), "Original")
        self.assertNotIn(first, w.opened)

    def test_format_find_and_scratch(self):
        w = self.pad
        w.format.set_active_id("md")
        w.buf.set_text("Visit library")
        w.format_text("- [ ] ")
        w.find.set_text("LIBRARY")
        w.find_next(w.find)
        w.format_text("**")
        w.scratch.get_buffer().set_text("Shared idea")
        self.assertFalse(w.close_request())
        self.assertEqual(w.path.read_text(), "- [ ] Visit **library**")
        self.assertEqual(w.scratch_path.read_text(), "Shared idea")
        self.assertEqual(w.scratch_path.stat().st_mode & 0o777, 0o600)

    def test_unreadable_day_keeps_previous_selection(self):
        w = self.pad
        w.buf.set_text("Keep me")
        w.flush()
        first = w.path
        (n.NOTES / "2026-12-22.txt").write_bytes(b"\xff")
        w.open_day(dt.date(2026,12,22))
        self.assertEqual(w.path, first)
        self.assertEqual(w.drafts.get_active_id(), first.stem)
        self.assertEqual(w.day, dt.date(2026,12,21))

    def test_fallback_without_sourceview(self):
        with patch.object(n, "GtkSource", None):
            pad = n.Pad(self.app)
            pad.open_day(dt.date(2026,12,22))
            pad.buf.set_text("Fallback")
            pad.flush()
            self.assertEqual(pad.path.read_text(), "Fallback")
            pad.destroy()

    def test_plain_text_and_format_preference(self):
        w = self.pad
        self.assertEqual(w.format.get_active_id(), "text")
        self.assertFalse(w.tools.get_visible())
        text = "# Keep the literal heading\n**no formatting**"
        w.buf.set_text(text)
        w.flush()
        day = w.day
        w.open_day(day)
        self.assertEqual(w.format.get_active_id(), "text")
        w.format.set_active_id("md")
        w.views["Split"].set_active(True)
        self.assertTrue(w.preview_scroll.get_visible())
        w.new_draft()
        self.assertFalse(w.preview_scroll.get_visible())
        self.assertFalse(w.tools.get_visible())
        w.open_day(day)
        self.assertEqual(w.format.get_active_id(), "md")
        self.assertEqual(w.path.read_text(), text)

    def test_zoom_reopen_and_limits(self):
        w = self.pad
        w.set_zoom(400)
        self.assertEqual(w.zoom, 300)
        w.set_zoom(40)
        self.assertEqual(w.zoom, 70)
        w.set_zoom(150)
        other = n.Pad(self.app)
        self.addCleanup(other.destroy)
        self.assertEqual(other.zoom, 150)
        other.reset_zoom.clicked()
        self.assertEqual(other.zoom, 100)

    def test_shared_voice_actions(self):
        w = self.pad
        w.buf.set_text("a short note")
        w.buf.select_range(w.buf.get_iter_at_offset(2), w.buf.get_iter_at_offset(7))
        with patch.object(w, "launch_voice") as launch:
            w.talk()
            launch.assert_not_called()
            w.speak()
            command = launch.call_args.args[0]
            self.assertEqual(command[0].name, "voice_player.py")
            self.assertNotIn("short", str(command))
            launch.reset_mock()
            w.buf.place_cursor(w.buf.get_end_iter())
            w.talk()
            self.assertEqual(launch.call_args.args[0][0].name, "voice_overlay.py")

    def test_reader_receives_private_selection(self):
        w = self.pad
        w.buf.set_text("Read only this phrase")
        w.buf.select_range(w.buf.get_iter_at_offset(5), w.buf.get_iter_at_offset(9))
        def inspect_file(command, pass_fds):
            self.assertEqual(Path(command[-1]).read_text(), "only")
            self.assertEqual(command[-1], f"/proc/self/fd/{pass_fds[0]}")
        with patch.object(w, "launch_voice", side_effect=inspect_file) as launch:
            w.speak()
            launch.assert_called_once()

    def test_calendar_switch_and_schedule(self):
        w = self.pad
        w.events_path.parent.mkdir()
        w.events_path.write_text("[2026-12-23T15]\ntitle=Review\nduration=2\n"
                                 "[2026-12-23T09]\ntitle=Check in\n")
        w.refresh_events()
        self.assertTrue(w.calendar.get_day_is_marked(23))
        w.buf.set_text("Keep this text")
        first = w.path
        w.calendar.select_day(23)
        self.assertEqual(w.day, dt.date(2026, 12, 23))
        self.assertEqual(first.read_text(), "Keep this text")
        rows = w.agenda.get_children()
        self.assertEqual(rows[0].get_tooltip_text(), "09:00 – 10:00   Check in")
        self.assertEqual(rows[1].get_tooltip_text(), "15:00 – 17:00   Review")
        with patch.object(n.sp, "Popen") as launch:
            w.open_calendar()
            self.assertEqual(launch.call_args.args[0][-2:], ["--calendar-date", "2026-12-23"])
        w.events_path.unlink()
        w.refresh_events()
        self.assertFalse(w.calendar.get_day_is_marked(23))

    def test_pane_layout(self):
        w = self.pad
        w.layout["left_width"] = 340
        w.folds["Calendar"].set_expanded(False)
        w.folds["Quick scratchpad"].set_expanded(False)
        other = n.Pad(self.app)
        self.addCleanup(other.destroy)
        other.open_day(w.day)
        self.assertFalse(other.folds["Calendar"].get_expanded())
        self.assertFalse(other.folds["Quick scratchpad"].get_expanded())
        self.assertEqual(other.layout["left_width"], 340)
        self.assertTrue(other.folds["Schedule"].get_expanded())

if __name__ == "__main__":
    unittest.main()
