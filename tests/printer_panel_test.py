import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import printer_panel as panel


class PrintTest(unittest.TestCase):
    def setUp(self):
        self.conn = Mock()
        self.conn.getPrinters.return_value = {"Desk": {"device-uri": "ipp://Desk._ipp._tcp.local/"}}
        self.attrs = {"printer-state": 3, "printer-is-accepting-jobs": True}
        self.conn.getPrinterAttributes.return_value = self.attrs
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.tmp) / "sample.pdf"
        self.path.write_bytes(b"%PDF-1.4")
        self.conn.printFile.return_value = 12

    def send(self):
        panel.submit(self.conn, "Desk", "Letter", "Gray", self.path)

    def test_usb_size(self):
        directory = Path(self.tmp)
        (directory / "test.state").write_text('[device]\nhttp-port=60000\ndns-sd-override="Desk"\n')
        with patch.object(panel.subprocess, "check_output", return_value=" media-ready (keyword) = oe_photo-l_3.5x5in"):
            self.assertEqual(panel.usb_media("ipp://Desk._ipp._tcp.local/", directory), ["oe_photo-l_3.5x5in"])
            self.assertEqual(panel.usb_media("ipp://Other._ipp._tcp.local/", directory), [])

    def test_mismatch_then_letter(self):
        with patch.object(panel, "usb_media", return_value=["oe_photo-l_3.5x5in"]):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                self.send()
        self.conn.printFile.assert_not_called()
        self.attrs["media-ready"] = "na_letter_8.5x11in"
        self.send()
        self.conn.printFile.assert_called_once()
        options = self.conn.printFile.call_args.args[3]
        self.assertEqual(options["print-color-mode"], "monochrome")
        self.assertEqual(options["copies"], "1")

    def test_paused_missing_and_invalid(self):
        self.path.write_bytes(b"wrong format")
        with self.assertRaisesRegex(ValueError, "PDF"):
            self.send()
        self.attrs["printer-state"] = 5
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.send()
        self.conn.getPrinters.return_value = {}
        with self.assertRaisesRegex(ValueError, "disconnected"):
            self.send()
        self.conn.printFile.assert_not_called()
