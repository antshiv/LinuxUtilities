import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mouse


class MouseTests(unittest.TestCase):
    def setUp(self):
        self.device = mouse.Mouse(
            "CadMouse Pro Wireless",
            "Bluetooth",
            "256f:c654",
            "/dev/input/event6",
            Path("/sys/test"),
        )
        self.old = {"speed": 0.0, "natural": 0, "buttons": tuple(range(1, 13))}

    def test_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for n, (name, bus) in enumerate(
                [
                    ("TouchPad", "0003"),
                    ("TrackPoint", "0003"),
                    ("CadMouse Pro Wireless", "0005"),
                    ("Logitech MX", "0003"),
                ]
            ):
                root = base / f"mouse{n}/device"
                (root / "id").mkdir(parents=True)
                (root / "capabilities").mkdir()
                (root / "capabilities/rel").write_text("1943")
                (root / "name").write_text(name)
                (root / "id/bustype").write_text(bus)
                (root / f"event{n}").mkdir()
            self.assertEqual(
                [(m.name, m.bus) for m in mouse.mice(base)],
                [("CadMouse Pro Wireless", "Bluetooth"), ("Logitech MX", "USB")],
            )

    def test_properties(self):
        props = "libinput Left Handed Enabled (2): 0\nlibinput Accel Speed (42): -0.320000\nlibinput Accel Speed Default (43): 0.000000"
        self.assertEqual(mouse.properties(props), {"left": 0, "speed": -0.32})

    def test_wrong_mouse_and_stale_id(self):
        with (
            patch.object(mouse, "mice", return_value=[self.device]),
            patch.object(
                mouse,
                "xi",
                side_effect=[
                    "CadMouse Pro Wireless id=8 [slave pointer (2)]",
                    'Device Node (2): "/dev/input/event9"',
                ],
            ),self.assertRaises(ValueError)
        ):
            mouse.snapshot(self.device)
        with (
            patch.object(mouse, "snapshot", return_value=("9", self.old)),
            patch.object(mouse, "write") as write,
        ):
            with self.assertRaises(ValueError):
                mouse.apply(self.device, "7", self.old, dict(self.old, speed=0.3))
            write.assert_not_called()

    def test_limits(self):
        for change in [
            {"buttons": (0, *range(2, 13))},
            {"speed": 1.5},
            {"buttons": (1, 2, 3)},
            {"natural": 3},
        ]:
            with self.assertRaises(ValueError):
                mouse.validate(self.old, self.old | change)
        mouse.validate(
            self.old, self.old | {"buttons": (*range(1, 8), 9, 8, 10, 11, 12)}
        )

    def test_incomplete_apply_rolls_back(self):
        state = self.old.copy()

        def change(device, key, value):
            if key == "natural":
                raise OSError("rejected")
            state[key] = value

        with (
            patch.object(mouse, "snapshot", side_effect=lambda m: ("7", state.copy())),
            patch.object(mouse, "write", side_effect=change),
        ):
            with self.assertRaises(OSError):
                mouse.apply(
                    self.device, "7", self.old, self.old | {"speed": 0.5, "natural": 1}
                )
            self.assertEqual(self.old, state)

    def test_no_wayland_writes_and_optional_install(self):
        with (
            patch.dict(os.environ, DISPLAY=":0", XDG_SESSION_TYPE="wayland"),
            patch.object(mouse.sp, "run") as run,
            patch.object(mouse.shutil, "which", return_value=None),
            patch.object(mouse, "can_install", return_value=True),
            patch("builtins.input", return_value="n"),
        ):
            with self.assertRaises(ValueError):
                mouse.xi("list")
            self.assertEqual(mouse.install("input-remapper"), 0)
            run.assert_not_called()
