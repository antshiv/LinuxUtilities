import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "voice_pane_bridge.py"
PANE_ID = "urn:uuid:11111111-2222-3333-4444-555555555555"


class PaneBridgeTest(unittest.TestCase):
    def test_exact_pane_delivery_displays_but_does_not_execute(self):
        with tempfile.TemporaryDirectory() as runtime:
            env = dict(os.environ, XDG_RUNTIME_DIR=runtime, TERMINATOR_UUID=PANE_ID)
            receiver = subprocess.Popen(
                [sys.executable, str(SCRIPT), "listen", "--once"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            try:
                path = Path(runtime) / "linuxutilities-pane-bridge" / "11111111-2222-3333-4444-555555555555.sock"
                for _ in range(100):
                    if path.exists():
                        break
                    time.sleep(0.01)
                message = "echo SHOULD_NOT_EXECUTE"
                sent = subprocess.run(
                    [sys.executable, str(SCRIPT), "send", "--uuid", PANE_ID],
                    input=message, env=env, capture_output=True, text=True, timeout=3,
                )
                stdout, stderr = receiver.communicate(timeout=3)
                self.assertEqual(sent.returncode, 0, sent.stderr)
                self.assertEqual(sent.stdout.strip(), "RECEIVED")
                self.assertEqual(receiver.returncode, 0, stderr)
                self.assertIn(message, stdout)
                self.assertNotIn("SHOULD_NOT_EXECUTE\n", stdout.replace(message, ""))
                self.assertFalse(path.exists())
            finally:
                if receiver.poll() is None:
                    receiver.terminate()
                    receiver.communicate(timeout=3)

    def test_no_receiver_is_not_acknowledged(self):
        with tempfile.TemporaryDirectory() as runtime:
            env = dict(os.environ, XDG_RUNTIME_DIR=runtime)
            sent = subprocess.run(
                [sys.executable, str(SCRIPT), "send", "--uuid", PANE_ID],
                input="test", env=env, capture_output=True, text=True, timeout=3,
            )
            self.assertNotEqual(sent.returncode, 0)
            self.assertNotIn("RECEIVED", sent.stdout)


if __name__ == "__main__":
    unittest.main()
