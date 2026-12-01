#!/usr/bin/env python3
"""Pane delivery contracts; never send input to a real desktop."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_send_pane as sender


WINDOW = "urn:uuid:11111111-1111-1111-1111-111111111111"
PANE_A = "urn:uuid:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PANE_B = "urn:uuid:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
TERMINALS = [(WINDOW, PANE_A, "Agent A", "Agent A"), (WINDOW, PANE_B, "Agent B", "Agent B")]
TARGET = (WINDOW, PANE_B, "Window 1", "Shell 2: Agent B")


class PaneSenderTest(unittest.TestCase):
    def test_windowfocus_error_requires_matching_active_xid(self):
        error = subprocess.CalledProcessError(1, ["xdotool", "windowfocus"])
        with patch.object(sender, "_run", side_effect=["", "", error]), \
             patch.object(sender, "_active_window", return_value=0x123):
            sender._focus_window("0x123")
        with patch.object(sender, "_run", side_effect=["", "", error]), \
             patch.object(sender, "_active_window", return_value=0x456):
            with self.assertRaises(subprocess.CalledProcessError):
                sender._focus_window("0x123")

    def test_resolve_exact_window_and_shell(self):
        self.assertEqual(sender.resolve_target(1, 2, TERMINALS), TARGET)
        with self.assertRaises(sender.DeliveryError):
            sender.resolve_target(2, 1, TERMINALS)

    def test_resolve_stable_pane_id_after_window_number_changes(self):
        self.assertEqual(sender.resolve_pane_id(PANE_B, TERMINALS), TARGET)
        shifted = [("00000000-0000-0000-0000-000000000000", PANE_A, "Other", "Other"), *TERMINALS]
        resolved = sender.resolve_pane_id(PANE_B, shifted)
        self.assertEqual(resolved[1], PANE_B)
        self.assertNotEqual(resolved[2], TARGET[2])
        with self.assertRaisesRegex(sender.DeliveryError, "unavailable"):
            sender.resolve_pane_id("urn:uuid:cccccccc-cccc-cccc-cccc-cccccccccccc", TERMINALS)
        with self.assertRaisesRegex(sender.DeliveryError, "must be a Terminator UUID"):
            sender.resolve_pane_id("not-a-pane", TERMINALS)

    def test_rejects_multiline_and_oversized_input(self):
        for message in ("bad\ncommand", "x" * 4097, ""):
            with self.assertRaises(sender.DeliveryError):
                sender.send_to_pane(TARGET, message)

    def test_rejects_disappeared_target_before_typing(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A]
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_run") as run:
            with self.assertRaises(sender.DeliveryError):
                sender.send_to_pane(TARGET, "hello")
            run.assert_not_called()

    def test_draft_targets_exact_pane_after_cycle(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A, PANE_B]
        api.get_window.return_value = WINDOW
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_x11_windows", return_value=["0x123"]), \
             patch.object(sender, "_focus_window"), \
             patch.object(sender, "_active_window", return_value=0x123), \
             patch.object(sender, "_focused_in_window", side_effect=[PANE_A, PANE_A, PANE_A, PANE_B, PANE_B, PANE_B]), \
             patch.object(sender, "discover_terminals", return_value=TERMINALS), \
             patch.object(sender, "_run") as run:
            result = sender.send_to_pane(TARGET, "hello")
        self.assertIn("draft typed", result)
        self.assertIn(("xdotool", "key", "--clearmodifiers", "ctrl+Tab"), [call.args for call in run.call_args_list])
        self.assertTrue(any(call.args == ("xdotool", "type", "--clearmodifiers", "--delay", "35", "--", "hello")
                            for call in run.call_args_list))
        self.assertNotIn(("xdotool", "key", "--clearmodifiers", "Return"), [call.args for call in run.call_args_list])

    def test_focus_change_before_type_fails_closed(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A, PANE_B]
        api.get_window.return_value = WINDOW
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_x11_windows", return_value=["0x123"]), \
             patch.object(sender, "_focus_window"), \
             patch.object(sender, "_active_window", return_value=0x123), \
             patch.object(sender, "_focused_in_window", side_effect=[PANE_A, PANE_A, PANE_B, PANE_A]), \
             patch.object(sender, "discover_terminals", return_value=TERMINALS), \
             patch.object(sender, "_run") as run:
            with self.assertRaisesRegex(sender.DeliveryError, "before typing"):
                sender.send_to_pane(TARGET, "hello", submit=True)
        self.assertFalse(any(call.args[:2] == ("xdotool", "type") for call in run.call_args_list))

    def test_no_match_to_x11_window_fails_closed(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A, PANE_B]
        api.get_window.return_value = WINDOW
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_x11_windows", return_value=["0x123"]), \
             patch.object(sender, "_focus_window"), \
             patch.object(sender, "_active_window", return_value=0x123), \
             patch.object(sender, "_focused_in_window", return_value=None), \
             patch.object(sender, "_run") as run:
            with self.assertRaisesRegex(sender.DeliveryError, "uniquely map"):
                sender.send_to_pane(TARGET, "hello")
        run.assert_not_called()

    def test_stale_unrelated_x11_window_is_skipped(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A, PANE_B]
        api.get_window.return_value = WINDOW
        stale = subprocess.CalledProcessError(1, ["xdotool", "windowfocus"])
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_x11_windows", return_value=["0xdead", "0x123"]), \
             patch.object(sender, "_focus_window", side_effect=[stale, None, None]), \
             patch.object(sender, "_active_window", return_value=0x123), \
             patch.object(sender, "_focused_in_window", return_value=PANE_B), \
             patch.object(sender, "discover_terminals", return_value=TERMINALS), \
             patch.object(sender, "_run") as run:
            self.assertIn("draft typed", sender.send_to_pane(TARGET, "hello"))
        self.assertTrue(any(call.args[:2] == ("xdotool", "type") for call in run.call_args_list))

    def test_focus_mapping_retries_once_after_dbus_lag(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A, PANE_B]
        api.get_window.return_value = WINDOW
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_x11_windows", return_value=["0x123"]) as windows, \
             patch.object(sender, "_focus_window"), \
             patch.object(sender, "_active_window", return_value=0x123), \
             patch.object(sender, "_focused_in_window",
                          side_effect=[None, PANE_B, PANE_B, PANE_B, PANE_B, PANE_B]), \
             patch.object(sender, "discover_terminals", return_value=TERMINALS), \
             patch.object(sender, "_run") as run:
            self.assertIn("draft typed", sender.send_to_pane(TARGET, "hello"))
        self.assertEqual(windows.call_count, 2)
        self.assertTrue(any(call.args[:2] == ("xdotool", "type") for call in run.call_args_list))

    def test_only_stale_x11_windows_never_type(self):
        api = Mock()
        api.get_terminals.return_value = [PANE_A, PANE_B]
        api.get_window.return_value = WINDOW
        stale = subprocess.CalledProcessError(1, ["xdotool", "windowfocus"])
        with patch.object(sender, "_api_for", return_value=api), \
             patch.object(sender, "_x11_windows", return_value=["0xdead"]), \
             patch.object(sender, "_focus_window", side_effect=stale), \
             patch.object(sender, "_run") as run:
            with self.assertRaisesRegex(sender.DeliveryError, "uniquely map"):
                sender.send_to_pane(TARGET, "hello")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
