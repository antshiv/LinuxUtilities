import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import desktop_runtime as desktop
import portable


class PortableTests(unittest.TestCase):
    def test_commands_preserve_argv(self):
        argv = ["ssh", "name", "path with spaces", "$(echo nope)"]
        for program, flags in [
            ("konsole", ["--separate", "-e"]),
            ("gnome-terminal", ["--wait", "--"]),
            ("terminator", ["-u", "-x"]),
        ]:
            with (
                patch.dict(os.environ, {"TERMINAL": program}),
                patch.object(desktop.shutil, "which", return_value=True),
            ):
                self.assertEqual(
                    desktop.terminal_command(argv), [program, *flags, *argv]
                )

    def test_unknown_terminal_and_keyboard(self):
        with patch.object(desktop.shutil, "which", return_value=None):
            with self.assertRaises(FileNotFoundError):
                desktop.terminal_command(["ssh"])
            self.assertIsNone(desktop.keyboard_command())

    def test_session(self):
        with (
            patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}),
            patch.object(desktop.shutil, "which", return_value=True),
        ):
            self.assertEqual(
                desktop.keyboard_command(), ["gnome-control-center", "keyboard"]
            )

    def test_packages(self):
        for distro, manager in [
            ("fedora", "dnf"),
            ("arch", "pacman"),
            ("debian", "apt"),
        ]:
            self.assertIn(
                "sudo " + manager + " ", portable.packages({"ID_LIKE": distro})
            )
        self.assertNotIn("sudo", portable.packages({}))

    def test_user_install_preserves_existing_launcher(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"HOME": d, "XDG_DATA_HOME": d + "/data"}),
            patch.object(portable, "check"),
            patch.object(os, "geteuid", return_value=1000),
        ):
            old = Path(d) / ".local/bin/linuxutilities"
            old.parent.mkdir(parents=True)
            old.write_text("previous")
            portable.install()
            portable.install()
            self.assertEqual(old.read_text(), "previous")
            self.assertEqual(
                (old.parent / "linuxutilities-portable").resolve(), portable.LAUNCH
            )
            self.assertFalse((Path(d) / ".config/awesome").exists())
            self.assertTrue(
                (
                    Path(d) / "data/applications/linuxutilities-portable.desktop"
                ).is_file()
            )
