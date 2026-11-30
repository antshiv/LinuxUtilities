import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_reply_ledger as ledger
import voice_split


class SummaryShortcutTest(unittest.TestCase):
    def test_latest_file_survives_late_completion_and_is_private(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_STATE_HOME=tmp):
            target = ("window", "urn:uuid:00000000-0000-0000-0000-000000000001", "Window 1", "Shell 1")
            old, new = ledger.new_request(target), ledger.new_request(target)
            p = ledger.publish_latest_summary(old, "First.")
            self.assertEqual(ledger.publish_latest_summary(new, "Second."), p)
            ledger.publish_latest_summary(old, "Late first.")
            self.assertEqual(p.read_text(), "Second.\n")
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_shortcut_sends_to_original_uuid_without_recording(self):
        pane = "urn:uuid:00000000-0000-0000-0000-000000000001"
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_STATE_HOME=tmp), \
             patch.object(voice_split, "discover_terminals", return_value=[("win", pane, "shell", "")]), \
             patch.object(voice_split, "local_agent_panes", return_value={pane:"Codex"}), \
             patch.object(voice_split, "local_agent_workspace", return_value=Path(tmp)), \
             patch.object(voice_split, "send_to_shell") as send:
            self.assertEqual(voice_split.voice_turn(pane, summary=True), 0)
            self.assertEqual(send.call_args.kwargs["pane_id"], pane)
            self.assertTrue(send.call_args.kwargs["read_reply"])
            self.assertTrue(send.call_args.kwargs["keep_latest"])
            with patch.object(voice_split, "local_agent_workspace", return_value=None):
                with self.assertRaises(voice_split.DeliveryError):
                    send.call_args.kwargs["verify_agent"]()

    def test_ssh_origin_precedes_other_agents_and_has_no_local_reply_path(self):
        pane = "remote-pane"
        rows = [("win", pane, "Codex-looking title", ""), ("win", "other", "Local", "")]
        with patch.object(voice_split, "discover_terminals", return_value=rows), \
             patch.object(voice_split, "local_agent_panes", return_value={"other": "Codex"}), \
             patch.object(voice_split, "foreground_ssh_panes", return_value={pane:"71:100"}), \
             patch.object(voice_split.subprocess, "call", return_value=0) as recorder:
            self.assertEqual(voice_split.voice_turn(pane), 0)
            args = recorder.call_args.args[0]
            self.assertEqual(args[args.index("--pane-id") + 1], pane)
            self.assertEqual(args[args.index("--ssh-session") + 1], "71:100")
            self.assertNotIn("--read-reply", args)
