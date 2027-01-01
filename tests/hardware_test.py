import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hardware


class HardwareTests(unittest.TestCase):
    def test_inventory_separates_video_and_usb_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            sysroot = Path(tmp) / "sys"
            dev = Path(tmp) / "dev"
            dev.mkdir()
            (dev / "usbtmc0").touch()
            device = sysroot / "bus/usb/devices/2-1"
            device.mkdir(parents=True)
            for name, value in {
                "idVendor": "1edb",
                "idProduct": "be83",
                "busnum": "2",
                "devnum": "9",
                "product": "Blackmagic",
                "serial": "never-report",
            }.items():
                (device / name).write_text(value)
            videos = sysroot / "class/video4linux"
            videos.mkdir(parents=True)
            for i in range(2):
                node = device / f"video{i}"
                node.mkdir()
                (node / "index").write_text(str(i))
                (videos / node.name).symlink_to(node)
            state = hardware.inventory(sysroot, dev)
            self.assertEqual(state["blackmagic_video"], [str(dev / "video0")])
            self.assertEqual(state["ports"][0]["node"], str(dev / "usbtmc0"))
            self.assertEqual(state["usb"][0]["id"], "1edb:be83")
            self.assertFalse(state["usb"][0]["access"])
            self.assertNotIn("never-report", str(state))
            (device / "devnum").unlink()
            self.assertEqual(hardware.inventory(sysroot, dev)["usb"], [])

    def test_busy_preview(self):
        with (
            patch.object(
                hardware,
                "inventory",
                return_value={"blackmagic_video": ["/dev/video2"]},
            ),
            patch.object(hardware.shutil, "which", return_value="fuser"),
            patch.object(hardware.sp, "run") as run,
            patch.object(hardware.sp, "Popen") as popen,
        ):
            run.return_value.returncode = 0
            with self.assertRaises(ValueError):
                hardware.preview("/dev/video2")
            with self.assertRaises(ValueError):
                hardware.preview("/dev/video3")
            popen.assert_not_called()

    def test_build_command(self):
        with tempfile.TemporaryDirectory(prefix="lab project's ") as project:
            (Path(project) / "CMakeLists.txt").touch()
            target = "nrf5340dk/nrf5340/cpuapp"
            self.assertEqual(
                shlex.split(hardware.zephyr_command(project, target)),
                ["west", "build", "-b", target, "-d", project + "/build", project],
            )
            for bad in ("", "--help", "a;ls", "../invalid"):
                with self.assertRaises(ValueError):
                    hardware.zephyr_command(project, bad)


class OpenSwitcherTests(unittest.TestCase):
    def test_detect_without_optional_packages(self):
        with patch.dict(sys.modules, {"pyatem": None}):
            self.assertIn("Extreme ISO", hardware.usb_control("1edb:be83"))

    @patch.object(hardware.sp, "run")
    def test_no_changes_on_cancel_or_existing_install(self, run):
        with (
            patch.object(hardware, "usb_ready", side_effect=[True, False, False]),
            patch.object(hardware, "can_install", side_effect=[True, False]),
            patch("builtins.input", return_value="") as prompt,
        ):
            self.assertEqual(hardware.install_switcher(), 0)
            self.assertEqual(hardware.install_switcher(), 0)
            self.assertEqual(hardware.install_switcher(), 1)
            prompt.assert_called_once()
            run.assert_not_called()

    @patch.object(hardware.sp, "run")
    def test_install_only_after_confirmation(self, run):
        with (
            patch.object(hardware, "usb_ready", side_effect=[False, True, False]),
            patch.object(hardware, "can_install", return_value=True),
            patch("builtins.input", return_value="yes"),
        ):
            run.return_value.returncode = 0
            self.assertEqual(hardware.install_switcher(), 0)
            run.assert_called_once_with(
                [
                    "sudo",
                    "apt-get",
                    "install",
                    "--no-install-recommends",
                    "--no-remove",
                    "openswitcher",
                    "python3-pyatem",
                    "python3-usb",
                ],
                check=False,
            )
            run.return_value.returncode = 100
            self.assertEqual(hardware.install_switcher(), 100)
