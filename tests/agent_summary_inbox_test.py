import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_reply_ledger as ledger
import agent_summary_inbox as inbox


TARGET = ("window-uuid", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073",
          "Window 1", "Shell 5: Antsand | antsand.com")


class AgentSummaryInboxTest(unittest.TestCase):
    def test_changed_summary_synthesizes_once_then_reuses_reader(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.dict(os.environ, {"XDG_STATE_HOME": temporary}):
            record = ledger.new_request(TARGET)
            ledger.register_request(record)
            path = Path(record["summary_path"])
            path.write_text(f"Request ID: {record['id']}\nStatus: complete\n\nFirst update.\n")
            completed = ledger.completed_summary(record)
            page = path.parent / "summary.reader.html"
            def fake_reader(text_file, output_dir, title):
                self.assertEqual(text_file.read_text(), "First update.\n")
                page.write_text("reader")
                inbox.reader_audio(page).write_bytes(b"cached")
                return page, 2
            with patch.object(inbox, "make_reader", side_effect=fake_reader) as synthesize:
                result, built = inbox.build_or_reuse_reader(record, completed)
                self.assertTrue(built)
                self.assertEqual(result, page)
                self.assertEqual(synthesize.call_count, 1)
                latest = ledger.load_ledger()["requests"][-1]
                result, built = inbox.build_or_reuse_reader(latest, completed)
                self.assertFalse(built)
                self.assertEqual(synthesize.call_count, 1)
            self.assertEqual(inbox.summary_state(latest)[0], "reader ready, unchanged")
            inbox.reader_audio(page).unlink()
            self.assertEqual(inbox.summary_state(latest)[0], "new completed summary")

    def test_changed_source_stops_live_speech_and_preserves_retry(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {"XDG_STATE_HOME": temporary}):
            record = ledger.new_request(TARGET)
            ledger.register_request(record)
            path = Path(record["summary_path"])
            header = f"Request ID: {record['id']}\nStatus: complete\n\n"
            path.write_text(header + "First reply.")
            completed = ledger.completed_summary(record)

            def change_before_second_chunk(text_file, output_dir, title, *, before_play):
                before_play()
                path.write_text(header + "Updated reply.")
                before_play()
                self.fail("Changed source reached second playback chunk")

            with patch.object(inbox, "make_reader", side_effect=change_before_second_chunk):
                with self.assertRaisesRegex(ValueError, "changed during synthesis"):
                    inbox.build_or_reuse_reader(record, completed, play=True)
            latest = ledger.load_ledger()["requests"][-1]
            self.assertEqual(inbox.summary_state(latest)[0], "new completed summary")

    def test_missing_summary_does_not_become_ready(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.dict(os.environ, {"XDG_STATE_HOME": temporary}):
            record = ledger.new_request(TARGET)
            ledger.register_request(record)
            self.assertEqual(inbox.summary_state(record), ("confirmed_not_typed", None))
            with self.assertRaises(TimeoutError):
                inbox.wait_for_summary(record, 0)

    def test_request_selection_uses_exact_id_or_pane(self):
        records = [{"id": "one", "pane_id": "a"}, {"id": "two", "pane_id": "b"}]
        self.assertEqual(inbox.select_request(records, pane_id="a")["id"], "one")
        self.assertEqual(inbox.select_request(records, request_id="two")["pane_id"], "b")
        with self.assertRaises(ValueError):
            inbox.select_request(records, request_id="missing")


if __name__ == "__main__":
    unittest.main()
