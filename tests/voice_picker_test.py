"""Test the actual keyboard protocol without starting a microphone or SSH."""
import os
from pathlib import Path
import sys
import unittest
try:
    import pexpect
except ImportError:
    pexpect = None

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@unittest.skipUnless(pexpect, "needs pexpect for pseudo-terminal input")
class VoicePickerTest(unittest.TestCase):
    def check_keys(self, keys, result, remote=True, size=(15, 60)):
        code = ("from voice_picker import pick\n"
                f"try: print('chosen=' + repr(pick({remote}, 'test')))\n"
                "except KeyboardInterrupt: print('cancelled')")
        with pexpect.spawn(sys.executable, ["-c", code], cwd=str(SCRIPTS),
                           env=dict(os.environ, TERM="xterm-256color"), dimensions=size,
                           timeout=4, encoding="utf-8") as p:
            p.expect_exact("VOICE")
            p.send(keys)
            p.expect_exact("cancelled" if result is None else "chosen=" + repr(result))
            p.expect(pexpect.EOF)

    def test_enter_and_shortcuts(self):
        for key in ("", "m", "c", "p", "b", "n"):
            self.check_keys(key.upper() + "\r", key)

    def test_arrows_and_small_pane(self):
        self.check_keys("\x1b[B\r", "b")
        self.check_keys("\x1b[A\r", "p", size=(7, 35))
        self.check_keys("\x1bOB\x1bOB\r", "n")

    def test_filter_and_no_match(self):
        self.check_keys("/nano\r", "m")
        self.check_keys("/ryzen\t\r", "c")
        self.check_keys("/parx\r\x7fa\r", "p")
        self.check_keys("/local batch\r", "b")

    def test_disabled_remote_and_cancel(self):
        self.check_keys("p\r", "", remote=False)
        self.check_keys("/ryzen\r\x04", None, remote=False)
        self.check_keys("\x1b", None)
        self.check_keys("/nano\x1b\r", "")
