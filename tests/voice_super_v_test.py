"""Exercise note isolation and the lifetime of the desktop key grab."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import voice_shortcut
import voice_split


class DesktopTest(unittest.TestCase):
    def test_existing_take_precedes_notes_or_center(self):
        with patch.object(sys, "argv", ["split", "--active-window", "35"]), \
                patch.object(voice_split, "restore_overlay", return_value=True), \
                patch.object(voice_split, "notes_action") as notes:
            self.assertEqual(voice_split.main(), 0)
            notes.assert_not_called()

    def test_note_split_never_selects_an_agent(self):
        with patch.object(sys, "argv", ["split", "--note", "--record-for", "origin",
                                       "--port", "13345", "--server-model", "parakeet"]), \
                patch.object(voice_split, "voice_turn") as agent, \
                patch.object(voice_split.subprocess, "call", return_value=0) as call:
            self.assertEqual(voice_split.main(), 0)
            agent.assert_not_called()
            command = call.call_args.args[0]
            self.assertIn("--copy-note", command)
            self.assertNotIn("--pane-id", command)
            self.assertNotIn("--submit", command)
            self.assertEqual(command[-4:], ["--server-port", "13345", "--server-model", "parakeet"])

    def test_welcome_connects_to_current_local_port(self):
        with patch.object(voice_shortcut.subprocess, "call", return_value=0) as call, \
                patch("builtins.input", return_value=""):
            self.assertEqual(voice_shortcut.welcome(12345, "whisper", True), 0)
            self.assertIn("--copy-note", call.call_args.args[0])
            self.assertIn("12345", call.call_args.args[0])

    @unittest.skipUnless(os.getenv("DISPLAY") and "xvfb-run" in os.getenv("XAUTHORITY", ""),
                         "only grab keys on the test Xvfb display")
    def test_hotkey_cannot_steal_an_existing_binding_and_releases_on_close(self):
        first = voice_shortcut.Shortcut(8110, "whisper")
        try:
            with self.assertRaisesRegex(ValueError, "already belongs"):
                voice_shortcut.Shortcut(8110, "whisper")
        finally:
            first.close()
        voice_shortcut.Shortcut(8110, "whisper").close()
