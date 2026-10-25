import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/voice_terminal_handoff.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("voice_terminal_handoff", SCRIPT)
handoff = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(handoff)


class VoiceTerminalHandoffTest(unittest.TestCase):
    def test_prompt_requires_explicit_unique_reply(self):
        prompt = handoff.request_prompt("What changed?", Path("/tmp/unique.txt"))
        self.assertIn("What changed?", prompt)
        self.assertIn("/tmp/unique.txt", prompt)
        self.assertIn("atomically", prompt)

    def test_local_reply_not_stale_or_unbounded(self):
        with tempfile.TemporaryDirectory() as temp:
            reply = Path(temp) / "reply.txt"
            self.assertIsNone(handoff.read_reply("local", reply))
            reply.write_text("Completed the check.\n", encoding="utf-8")
            self.assertEqual(handoff.read_reply("local", reply), "Completed the check.")
            reply.write_bytes(b"x" * (handoff.MAX_REPLY_BYTES + 1))
            with self.assertRaises(RuntimeError):
                handoff.read_reply("local", reply)

    @patch.object(handoff, "remote", return_value="Answer\n")
    def test_remote_reads_only_requested_file(self, remote):
        path = Path("/home/antshiv/.local/state/linuxutilities/voice_replies/abc.txt")
        self.assertEqual(handoff.read_reply("p3", path), "Answer")
        self.assertIn(str(path), remote.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
