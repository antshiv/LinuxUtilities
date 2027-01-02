"""Exercise overlay controls and delivery without recording or touching focus."""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_overlay as v
import voice_send_pane as sender


class OverlayTests(unittest.TestCase):
    def test_missing_bus_does_not_enter_native_accessibility(self):
        with patch.object(v.dbus, "SessionBus", side_effect=v.dbus.DBusException("offline")), \
                patch.object(v.Atspi, "get_desktop") as desktop:
            self.assertIsNone(v.focused_field(123))
            desktop.assert_not_called()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "transcript.txt"
        self.path.write_text("Café test.")
        self.overlay = v.Overlay.__new__(v.Overlay)
        self.overlay.worker = Mock()
        self.overlay.status = "Listening"
        self.overlay.cancelled = False
        self.overlay.result = None
        self.overlay.started = time.monotonic()
        self.overlay.target = Mock()
        self.overlay.tts_available = True
        self.overlay.tts = False
        self.overlay.folder = self.path.parent
        self.overlay.held = False
        self.overlay.card = Mock()
        self.overlay.bars = []
        self.destination = v.Destination.__new__(v.Destination)
        self.destination.pane = None
        self.destination.field = Mock()
        self.destination.current = Mock(return_value=True)
        self.destination.pid = 123
        self.destination.xid = 555
        self.destination.caret = 3
        self.destination.field_path = "/field"
        self.destination.field.path = "/field"
        self.destination.field.get_n_selections.return_value = 0
        self.destination.field.get_caret_offset.return_value = 3

    def press(self, key, kind=v.Gdk.EventType.KEY_PRESS):
        self.overlay.key(None, SimpleNamespace(keyval=key, type=kind))

    def test_minimize_releases_keys_and_keeps_the_take(self):
        o = self.overlay
        o.compact = False
        o.windows = [o.card, Mock()]
        o.badge, o.seat = Mock(), Mock()
        o.tts = True
        worker, target = o.worker, o.target
        o.key(None, SimpleNamespace(keyval=v.Gdk.KEY_v, type=v.Gdk.EventType.KEY_PRESS,
                                    state=v.Gdk.ModifierType.MOD4_MASK))
        self.press(v.Gdk.KEY_v, v.Gdk.EventType.KEY_RELEASE)
        self.assertTrue(o.compact)
        o.seat.ungrab.assert_called_once()
        for w in o.windows:
            w.hide.assert_called_once()
        self.press(v.Gdk.KEY_Return)
        self.press(v.Gdk.KEY_Escape)
        self.assertFalse(o.cancelled)
        worker.stdin.write.assert_not_called()
        with patch.object(o, "grab_keyboard") as grab:
            o.restore()
            o.restore()
            grab.assert_called_once()
        target.bring_back.assert_called_once()
        self.assertIs(o.target, target)
        self.assertIs(o.worker, worker)
        self.assertTrue(o.tts)
        self.assertFalse(o.compact)
        self.assertEqual(o.status, "Listening")

    def test_busy_keyboard_leaves_bar_and_recording_available(self):
        o = self.overlay
        o.compact = True
        o.windows = [o.card]
        o.badge = Mock()
        with patch.object(o, "grab_keyboard", side_effect=RuntimeError), patch.object(v, "notify"):
            o.restore()
        self.assertTrue(o.compact)
        o.card.hide.assert_called_once()
        o.badge.hide.assert_not_called()
        o.worker.send_signal.assert_not_called()

    def test_limit_while_minimized_requires_review(self):
        o = self.overlay
        o.compact, o.badge = True, Mock()
        o.started -= 901
        o.worker.poll.return_value = 0
        with patch.object(v, "notify"):
            self.assertTrue(o.tick())
        self.assertEqual(o.status, "Review")
        self.assertIsNone(o.result)
        self.assertTrue(o.compact)
        o.target.deliver.assert_not_called()

    def test_return_never_activates_reused_window(self):
        d = self.destination
        d.window = Mock()
        d.window.is_destroyed.return_value = False
        with patch.object(v, "xdo", return_value=999), patch.object(v.sp, "run") as activate:
            d.bring_back()
            activate.assert_not_called()

    def test_enter_burst_waits_for_release(self):
        for _ in range(8):
            self.press(v.Gdk.KEY_Return)
        self.overlay.worker.stdin.write.assert_called_once_with(b"\n")
        self.overlay.worker.stdin.close.assert_called_once()
        self.overlay.worker.poll.return_value = 0
        self.assertTrue(self.overlay.tick())
        self.assertIsNone(self.overlay.result)
        self.press(v.Gdk.KEY_Return, v.Gdk.EventType.KEY_RELEASE)
        with patch.object(v.Gtk, "main_quit"):
            self.assertFalse(self.overlay.tick())
        self.assertEqual(self.overlay.result, self.path)

    def test_escape_during_finalization(self):
        self.press(v.Gdk.KEY_KP_Enter)
        self.press(v.Gdk.KEY_Escape)
        self.overlay.worker.poll.return_value = 0
        self.assertFalse(self.overlay.tick())
        self.assertIsNone(self.overlay.result)

    def test_unexpected_worker_exit_never_sends(self):
        self.overlay.worker.poll.return_value = 0
        self.assertFalse(self.overlay.tick())
        self.assertIsNone(self.overlay.result)

    def test_review_copy_closes_without_delivery(self):
        o = self.overlay
        o.status, o.phrase = "Review", "New dictated text"
        event = SimpleNamespace(type=v.Gdk.EventType.KEY_PRESS, keyval=v.Gdk.KEY_c,
                                state=v.Gdk.ModifierType.CONTROL_MASK)
        with patch.object(v, "copy_transcript") as copy:
            o.key(None, event)
            copy.assert_called_once_with(o.phrase)
        self.assertTrue(o.cancelled)
        self.assertIsNone(o.result)
        o.target.deliver.assert_not_called()

    def test_failed_handoff_copy_requires_explicit_choice(self):
        with patch.object(v.Gtk, "MessageDialog") as factory, patch.object(v, "copy_transcript") as copy:
            dialog = factory.return_value
            dialog.run.return_value = v.Gtk.ResponseType.CANCEL
            v.recover_delivery(self.path)
            copy.assert_not_called()
            dialog.run.return_value = v.Gtk.ResponseType.ACCEPT
            v.recover_delivery(self.path)
            copy.assert_called_once_with("Café test.")
            self.assertEqual(dialog.destroy.call_count, 2)

    def test_focus_change_prevents_delivery(self):
        self.destination.current.return_value = False
        with self.assertRaises(RuntimeError):
            self.destination.deliver(self.path)
        self.destination.field.insert_text.assert_not_called()

    def test_moved_caret_or_new_field_prevents_delivery(self):
        field = self.destination.field
        field.get_caret_offset.return_value = 9
        for node in (field, Mock(), None):
            with patch.object(v, "focused_field", return_value=node), self.assertRaises(RuntimeError):
                self.destination.deliver(self.path)
        field.insert_text.assert_not_called()

    def test_utf8_field_once(self):
        field = self.destination.field
        with (
            patch.object(v, "focused_field", return_value=field),
            patch.object(v.os, "readlink", return_value="/bin/editor"),
        ):
            self.destination.deliver(self.path)
        field.insert_text.assert_called_once_with(3, "Café test.", 11)

    def test_locked_pane_must_never_cycle_windows(self):
        with (
            patch.dict(v.os.environ, LINUXUTILS_OVERLAY_XID="555"),
            patch.object(sender, "_verify_owner"),
            patch.object(sender, "_api_for"),
            patch.object(sender, "focus_target") as cycle,
            patch.object(sender, "_active_window", return_value=777),
            patch.object(sender, "transfer") as paste,
        ):
            with self.assertRaises(sender.DeliveryError):
                sender.send_to_pane(("window", "pane", "window 1", "shell 4"), "test", submit=True)
            cycle.assert_not_called()
            paste.assert_not_called()

    def test_tab_waits_for_explicit_confirmation(self):
        o = self.overlay
        o.scroll = o.max_scroll = 0
        o.review_confirm = False
        self.press(v.Gdk.KEY_Tab)
        self.press(v.Gdk.KEY_Tab, v.Gdk.EventType.KEY_RELEASE)
        o.worker.poll.return_value = 0
        self.assertTrue(o.tick())
        self.assertEqual((o.status, o.phrase, o.result), ("Review", "Café test.", None))
        self.press(v.Gdk.KEY_Return, v.Gdk.EventType.KEY_RELEASE)
        self.assertIsNone(o.result)
        with patch.object(v.Gtk, "main_quit"):
            self.press(v.Gdk.KEY_Return)
            self.press(v.Gdk.KEY_Return, v.Gdk.EventType.KEY_RELEASE)
        self.assertEqual(o.result, self.path)

    def test_remote_choice_requires_confirmation_and_restarts(self):
        o = self.overlay
        o.models = [("", "Whisper Base", "Voice note"), ("p", "Parakeet", "Live")]
        o.model = 0
        o.selecting = False
        with patch.object(o, "stop_worker") as stop:
            self.press(v.Gdk.KEY_F1)
            stop.assert_called_once()
        self.press(v.Gdk.KEY_p)
        self.assertEqual((o.status, o.model, o.worker), ("Models", 0, None))
        self.press(v.Gdk.KEY_Return)
        self.press(v.Gdk.KEY_Return, v.Gdk.EventType.KEY_RELEASE)
        self.assertEqual((o.status, o.model), ("Preparing", 1))
        with patch.object(v.sp, "Popen") as popen:
            popen.return_value.pid = 456
            o.start()
            cmd = popen.call_args.args[0]
            self.assertEqual(cmd[cmd.index("--overlay-model") + 1], "p")

    def test_tts_toggle_does_not_change_submission(self):
        d = self.destination
        d.pane, d.prompt, d.workspace = "agent", None, Path("/workspace")
        with (
            patch.object(v, "active_origin", return_value=d.pane),
            patch.object(v, "local_agent_workspace", return_value=d.workspace),
            patch.dict(v.os.environ),
            patch("voice_note.send_to_shell") as send,
        ):
            d.deliver(self.path)
            self.assertFalse(send.call_args.kwargs["read_reply"])
            for status, enabled in [("Listening", True), ("Review", False)]:
                self.overlay.status = status
                self.press(v.Gdk.KEY_F3)
                self.press(v.Gdk.KEY_F3, v.Gdk.EventType.KEY_RELEASE)
                self.assertEqual(self.overlay.tts, enabled)
                d.deliver(self.path, tts=self.overlay.tts)
                self.assertEqual(send.call_args.kwargs["read_reply"], enabled)
                self.assertTrue(send.call_args.kwargs["review"]())
                send.call_args.kwargs["verify_agent"]()

    def test_shell_never_auto_submits(self):
        d = self.destination
        d.pane = "plain"
        d.prompt = ("bash", "42", "123", "/dev/pts/6")
        d.workspace = None
        with (
            patch.object(v, "active_origin", return_value=d.pane),
            patch.object(v, "foreground_prompt", return_value=d.prompt),
            patch.object(v, "local_agent_workspace", return_value=None),
            patch.dict(v.os.environ),
            patch("voice_note.send_to_shell") as send,
        ):
            d.deliver(self.path, tts=True)
            self.assertFalse(send.call_args.kwargs["review"]())
            self.assertFalse(send.call_args.kwargs["read_reply"])
            self.path.write_text("first\nsecond")
            with self.assertRaises(RuntimeError):
                d.deliver(self.path)
            send.assert_called_once()


class CenterVoiceTests(unittest.TestCase):
    def test_changed_plugin_pane_refuses_to_paste(self):
        with patch.dict(v.os.environ, LINUXUTILS_OVERLAY_XID="17", LINUXUTILS_BRIDGE_PANE="first"), \
                patch.object(sender,"live_focus",return_value="other"), patch.object(sender,"transfer") as paste:
            with self.assertRaises(sender.DeliveryError):
                sender.send_to_pane(("17","first","window","label"), "test", submit=True)
            paste.assert_not_called()

    def test_missing_center_selection_cannot_redirect(self):
        with patch.object(v,"xdo",return_value=18), patch("workspace_live.snapshot",return_value=[]), \
                patch("workspace_live.visit") as visit, patch.object(v,"Destination") as dest:
            with self.assertRaises(RuntimeError):
                v.route_destination(18,19,"stale")
            visit.assert_not_called()
            dest.assert_not_called()

    def test_center_paste_keeps_text_entry(self):
        from workspace_center import Center
        center = Mock()
        win = Mock()
        event = SimpleNamespace(state=v.Gdk.ModifierType.CONTROL_MASK,keyval=v.Gdk.KEY_v)
        win.get_focus.return_value = Mock(spec=v.Gtk.Entry)
        self.assertFalse(Center.on_voice_key(center,win,event))
        center.dictate.assert_not_called()
        win.get_focus.return_value = Mock(spec=v.Gtk.TreeView)
        self.assertTrue(Center.on_voice_key(center,win,event))
        center.dictate.assert_called_once_with()
