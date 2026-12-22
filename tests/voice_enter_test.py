"""Exercise real tty buffering without touching the desktop."""
from pathlib import Path
import os
import pty
import select
import subprocess
import unittest


class RecorderKeys(unittest.TestCase):
    def test_record_stop_and_confirmation_bursts_do_not_leak(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        os.write(master, b"\n\n")
        code = """import voice_note
print("submitted", voice_note.confirm_delivery(True), flush=True)
print("recovery", input("Next? "), flush=True)
"""
        with subprocess.Popen(['/usr/bin/python3', '-c', code], stdin=slave, stdout=slave, stderr=slave,
                              cwd=Path(__file__).resolve().parents[1]/'scripts') as proc:
            try:
                def until(token):
                    data = b''
                    while token not in data:
                        self.assertTrue(select.select([master], [], [], 3)[0], data)
                        data += os.read(master, 4096)
                    return data
                until(b'CANCEL:')
                self.assertFalse(select.select([master], [], [], .25)[0])
                os.write(master, b'\n\n\n')
                self.assertIn(b'submitted True', until(b'Next?'))
                self.assertFalse(select.select([master], [], [], .2)[0])
                os.write(master, b'COPY\n')
                until(b'recovery COPY')
                self.assertEqual(proc.wait(2), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
