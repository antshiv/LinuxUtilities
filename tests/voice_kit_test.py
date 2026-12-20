import contextlib
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/"scripts"))
import voice_http as client
import voice_send_pane as sender
import voice_note as note


class KitTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(sender, "transfer", side_effect=lambda xid, text, check, trigger: trigger())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_shortcut_uses_original_xid_without_scanning(self):
        target = "window", "pane", "Window 1", "Agent"
        api = Mock()
        api.get_terminals.return_value = ["pane", "recorder"]
        api.get_window.return_value = "window"
        with patch.dict(os.environ, LINUXUTILS_VOICE_XID="291"), \
                patch.object(sender, "_api_for", return_value=api), \
                patch.object(sender, "_verify_owner") as owner, \
                patch.object(sender, "_focus_window"), \
                patch.object(sender, "_x11_windows") as scan, \
                patch.object(sender, "_stable_focused_in_window", side_effect=[None, "recorder"]), \
                patch.object(sender, "_active_window", return_value=291), \
                patch.object(sender, "_focused_in_window", side_effect=["recorder", "recorder", "pane", "pane", "pane", "pane", "pane"]), \
                patch.object(sender, "discover_terminals", return_value=[target]), \
                patch.object(sender, "_run") as call:
            sender.send_to_pane(target, "test")
        owner.assert_called_once_with("0x123", "pane")
        scan.assert_not_called()
        self.assertEqual(sum(c.args[-1] == "shift+Insert" for c in call.call_args_list), 1)

    def test_agent_verification_cannot_mask_lost_focus(self):
        with patch.object(sender, "focus_target", return_value=("0x123", Mock())), \
                patch.object(sender, "_active_window", return_value=999), \
                patch.object(sender, "_run") as call:
            with self.assertRaises(sender.DeliveryError):
                sender.send_to_pane(("w","p","1","agent"), "hello", verify_agent=Mock(), submit=True)
            call.assert_not_called()

    def test_no_enter_if_focus_changes_after_typing(self):
        with patch.object(sender, "focus_target", return_value=("0x123", Mock())), \
                patch.object(sender, "_active_window", side_effect=[291, 999]), \
                patch.object(sender, "_focused_in_window", return_value="p"), \
                patch.object(sender, "_run") as call:
            with self.assertRaises(sender.DeliveryError):
                sender.send_to_pane(("w","p","1","agent"), "hello", submit=True)
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.args[-1], "shift+Insert")

    def test_clipboard_recovery_requires_opt_in(self):
        with patch.object(sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", side_effect=["","COPY"]), patch.object(note.subprocess,"run") as run:
            note.offer_copy("words")
            run.assert_not_called()
            note.offer_copy("words\n")
            self.assertEqual(run.call_args.kwargs["input"], "words")
            self.assertEqual(run.call_args.args[0][0], "xclip")

    def test_http_requires_same_instance_and_complete_decode(self):
        wav = Mock()
        with patch.object(client, "health", return_value="other"), patch.object(client,"request") as request:
            with self.assertRaises(ValueError):
                client.decode(wav, 8110, "original")
            request.assert_not_called()
        with patch.object(client, "health", return_value="original"), patch.object(client,"request") as request:
            request.return_value = dict(service_instance_id="original", complete=False, stop="limit", text="partial")
            with self.assertRaises(ValueError):
                client.decode(wav, 8110, "original")
            request.return_value.update(complete=True, stop="eos", text="final")
            self.assertEqual(client.decode(wav,8110,"original")[1]["transcript_text"], "final")

    def test_refuse_ssh_flags(self):
        connect = runpy.run_path(str(root/"voice"))["connection"]
        with self.assertRaises(ValueError):
            with connect("-oProxyCommand=x",8110):
                self.fail("invalid destination")
