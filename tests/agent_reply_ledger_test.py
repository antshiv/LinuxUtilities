import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_reply_ledger as ledger


TARGET = ("window-uuid", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073",
          "Window 1", "Shell 5: Analyze federated site UI hardening | antsand.com")


class ReplyLedgerTest(unittest.TestCase):
    def test_request_is_unique_private_and_completed_file_is_matched(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.dict(os.environ, {"XDG_STATE_HOME": temporary}):
            record = ledger.new_request(TARGET)
            ledger.register_request(record)
            path = Path(record["summary_path"])
            self.assertIn("antsand-com", str(path))
            self.assertIn("a95d276d-30c8-4438-9658-d4f138d07073", str(path))
            self.assertIsNone(ledger.completed_summary(record))
            self.assertEqual(len(ledger.load_ledger()["requests"]), 1)
            self.assertEqual(ledger.state_root().joinpath("ledger.json").stat().st_mode & 0o777, 0o600)
            path.write_text(f"Request ID: {record['id']}\nStatus: complete\n\nTests passed.\n")
            body, digest = ledger.completed_summary(record)
            self.assertEqual(body, "Tests passed.")
            self.assertEqual(len(digest), 64)
            ledger.update_request(record["id"], delivery="enter_sent")
            self.assertEqual(ledger.load_ledger()["requests"][0]["delivery"], "enter_sent")

    def test_wrong_request_id_and_old_file_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.dict(os.environ, {"XDG_STATE_HOME": temporary}):
            record = ledger.new_request(TARGET)
            ledger.register_request(record)
            path = Path(record["summary_path"])
            path.write_text("Request ID: old\nStatus: complete\n\nOld answer.\n")
            with self.assertRaisesRegex(ValueError, "matching completed"):
                ledger.completed_summary(record)
            path.write_text(f"Request ID: {record['id']}\nStatus: complete\n\nOld answer.\n")
            os.utime(path, ns=(record["created_ns"] - 5_000_000_000,
                                    record["created_ns"] - 5_000_000_000))
            with self.assertRaisesRegex(ValueError, "older than its request"):
                ledger.completed_summary(record)

    def test_remote_or_unstable_pane_id_cannot_get_local_return_path(self):
        with self.assertRaisesRegex(ValueError, "stable Terminator"):
            ledger.new_request(("window", "pane-1", "Window 1", "Shell 1"))

    def test_workspace_return_path_is_separate_from_central_ledger(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.dict(os.environ, {"XDG_STATE_HOME": temporary}):
            workspace = Path(temporary) / "antsand.com"
            workspace.mkdir()
            first = ledger.new_request(TARGET, workspace)
            second = ledger.new_request(TARGET, workspace)
            ledger.register_request(first)
            ledger.register_request(second)
            self.assertEqual(Path(first["summary_root"]),
                             workspace / ".codex_local" / "agent-replies")
            self.assertNotEqual(first["summary_path"], second["summary_path"])
            self.assertEqual(len(ledger.load_ledger()["requests"]), 2)
            self.assertFalse((workspace / "ledger.json").exists())


if __name__ == "__main__":
    unittest.main()
