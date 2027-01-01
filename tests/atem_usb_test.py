import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import atem_deck

available = bool(importlib.util.find_spec("usb") and importlib.util.find_spec("pyatem"))
if available:
    import atem_usb as adapter


class DeckTest(unittest.TestCase):
    def test_install_preserves_keys(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "pages").mkdir()
            page = root / "pages/Antshiv Studio.json"
            page.write_text(json.dumps({"keys": {"0x0": {"existing": True}}}))
            atem_deck.install(root, root / "linuxutilities")
            keys = json.loads(page.read_text())["keys"]
            self.assertTrue(keys["0x0"]["existing"])
            self.assertEqual(len(keys), 13)
            page.write_text('{"keys":{"6x3":{"existing":true}}}')
            with self.assertRaises(ValueError):
                atem_deck.install(root, root / "linuxutilities")
            self.assertTrue(json.loads(page.read_text())["keys"]["6x3"]["existing"])


@unittest.skipUnless(available, "optional python3-pyatem and python3-usb")
class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.handle = Mock()
        self.handle.write.side_effect = lambda ep, data, timeout: len(data)
        with patch.object(adapter.ExtremeUSB, "find_device", return_value=self.handle):
            self.link = adapter.ExtremeUSB()

    def test_commands(self):
        for i in range(1, 9):
            self.link.send_action(adapter.action(f"preview-{i}"))
            h, b = self.handle.write.call_args_list[-2:]
            self.assertEqual(h.args, (2, bytes.fromhex("00040001000000000000000c")))
            self.assertEqual(b.args, (2, struct.pack(">H2x4sBxH", 12, b"CPvI", 0, i)))
        for name, tag in [("cut", b"DCut"), ("auto", b"DAut")]:
            self.link.send_action(adapter.action(name))
            self.assertEqual(self.handle.write.call_args.args[1][4:8], tag)
        for name in ("program-1", "preview-9", "preview-0", ""):
            with self.assertRaises(ValueError):
                adapter.action(name)

    def test_usb_only_claims_control_interface(self):
        class Interface(list):
            bInterfaceClass = 255

        pair = Interface(
            SimpleNamespace(bEndpointAddress=n, bmAttributes=2) for n in [2, 130]
        )
        self.handle.get_active_configuration.return_value = {(2, 0): pair}

        def field(name, body):
            return struct.pack(">H2x4s", 8 + len(body), name) + body

        payload = (
            field(b"_pin", b"ATEM Mini Extreme ISO\0")
            + field(b"PrgI", b"\0\0\0\3")
            + field(b"PrvI", b"\0\0\0\1")
        )
        self.handle.read.side_effect = [
            bytes.fromhex("02000100"),
            struct.pack("<4sI4x", bytes.fromhex("04000100"), len(payload)),
            payload,
        ]
        with patch.object(adapter.usb, "util") as util:
            self.link.connect()
            self.assertEqual(self.link.state["program"], 3)
            self.assertEqual(self.link.state["preview"], 1)
            self.link.close()
            util.claim_interface.assert_called_once_with(self.handle, 2)
            util.release_interface.assert_called_once_with(self.handle, 2)
        for method in (
            "reset",
            "set_configuration",
            "detach_kernel_driver",
            "ctrl_transfer",
        ):
            getattr(self.handle, method).assert_not_called()

    def test_bad_field_and_monitor(self):
        with self.assertRaises(ConnectionError):
            self.link.observe(bytes(8))
        self.link.monitor = True
        self.link.send_action(adapter.action("cut"))
        self.handle.write.assert_not_called()
