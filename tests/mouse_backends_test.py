import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mouse_backends as backend


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.enterContext(patch.object(backend, "PRESETS", base / "presets"))
        self.device = SimpleNamespace(
            name="CadMouse Pro Wireless", source=base, node="/dev/input/event6"
        )
        (base / "capabilities").mkdir()
        bits = struct.calcsize("L") * 8
        (base / "capabilities/key").write_text("ff0000" + " 0" * (272 // bits))

    def test_write_read_and_refuse_conflict(self):
        self.assertEqual(
            set(backend.supported_buttons(self.device)), set(range(275, 280))
        )
        first = {275: "Copy", 276: "Paste"}
        backend.save_preset(self.device, {}, first)
        self.assertEqual(backend.read_preset(self.device), first)
        path = backend.preset_path(self.device)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            json.loads(path.read_text())[0]["input_combination"],
            [{"type": 1, "code": 275}],
        )
        with self.assertRaises(ValueError):
            backend.save_preset(self.device, {}, first)
        backend.save_preset(self.device, first, {277: "Mute"})
        self.assertEqual(backend.read_preset(self.device), {277: "Mute"})
        path.write_text("[{}]")
        with self.assertRaises(ValueError):
            backend.save_preset(self.device, {277: "Mute"}, first)
        self.assertEqual(path.read_text(), "[{}]")

    def test_no_arbitrary_input_or_path(self):
        for data in [{272: "Mute"}, {275: "other action"}, {}]:
            with self.assertRaises(ValueError):
                backend.preset_data(self.device, data)
        for name in ["..", "../bad", "a/b", ""]:
            self.device.name = name
            with self.assertRaises(ValueError):
                backend.preset_path(self.device)

    @patch.object(backend, "run")
    def test_daemon_commands(self, run):
        with self.assertRaises(ValueError):
            backend.remap(self.device, True)
        run.assert_not_called()
        backend.save_preset(self.device, {}, {276: "Copy"})
        backend.remap(self.device, True)
        run.assert_called_once_with(
            "input-remapper-control",
            "--command",
            "start",
            "--device",
            self.device.node,
            "--preset",
            "LinuxUtilities",
        )
        backend.remap(self.device, False)
        run.assert_called_with(
            "input-remapper-control", "--command", "stop", "--device", self.device.node
        )


class SensorTests(unittest.TestCase):
    @patch.object(backend, "run")
    def test_solaar(self, run):
        summary = "  1: Test Mouse\n     Device path  : /dev/hidraw5\n     Kind         : mouse\n     Serial number:  AB123456\n"
        config = "Test Mouse (Test) [1122:AB123456]\n\n# Sensitivity\n#   possible values: one of [ 400, 800 ], or higher/lower/highest/max/lowest/min\ndpi = 400\n\n# Wheel\nhires-smooth-invert = True\n\nother = True"
        run.side_effect = [
            summary,
            config,
            summary + summary,
            summary.replace("mouse", "keyboard"),
            summary,
            config.replace("AB123456", "BA123456"),
        ]
        settings = backend.solaar_settings()
        self.assertEqual([s.key for s in settings], ["dpi", "hires-smooth-invert"])
        self.assertEqual(settings[0].options, ("400", "800"))
        self.assertEqual(settings[1].current, "on")
        for _ in range(3):
            self.assertFalse(backend.solaar_settings())

    @patch.object(backend, "run")
    def test_ratbag(self, run):
        info = """tiny-hare - Model X
       Device Type: Mouse
Profile 0: (active)
  Resolutions:
    0: 400dpi (active)
  LED: 0, depth: rgb, mode: on, color: ffffff
Profile 1:
Profile 2: (disabled)"""
        run.side_effect = [
            "tiny-hare:      Model X",
            info,
            "400x400dpi",
            "400 800 1200",
            "Modes: off, on, cycle",
        ]
        settings = backend.ratbag_settings()
        self.assertEqual([s.key for s in settings], ["profile", "dpi", "LED 0"])
        self.assertEqual(settings[0].options, ("0", "1"))
        self.assertEqual(settings[1].options, ("400", "800", "1200"))
        self.assertEqual(settings[2].options, ("off", "on", "cycle"))

    def test_change_revalidates_before_and_after(self):
        old = backend.Setting(
            "ratbagctl", "tiny-hare", "Model X", "dpi", "400", ("400", "800"), "0"
        )
        new = backend.Setting(
            "ratbagctl", "tiny-hare", "Model X", "dpi", "800", ("400", "800"), "0"
        )
        with (
            patch.object(backend, "run") as run,
            patch.object(
                backend, "ratbag_settings", side_effect=[[], [old], [old], [old], [new]]
            ),
        ):
            for value in ("10000", "800"):
                with self.assertRaises(ValueError):
                    backend.change(old, value)
            run.assert_not_called()
            with self.assertRaisesRegex(ValueError, "did not confirm"):
                backend.change(old, "800")
            self.assertEqual(backend.change(old, "800"), [new])
            run.assert_called_with(
                "ratbagctl", "tiny-hare", "profile", "0", "dpi", "set", "800"
            )
