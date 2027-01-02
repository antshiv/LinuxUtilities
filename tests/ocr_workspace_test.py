"""Local OCR routing with no access to the desktop or model downloads."""

import fcntl
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import screen_ocr as ocr
import model_runner


class OcrRoutes(unittest.TestCase):
    def test_shortcut_marker_requires_live_lock(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(ocr, "CACHE", Path(tmp)),
        ):
            self.assertEqual(ocr.shortcut_running(), "")
            with (ocr.CACHE / "shortcut").open("w") as marker:
                marker.write("qwen-vl")
                marker.flush()
                fcntl.flock(marker, fcntl.LOCK_EX)
                self.assertEqual(ocr.shortcut_running(), "qwen-vl")
            self.assertEqual(ocr.shortcut_running(), "")

    def test_explicit_indra_with_qwen_installed(self):
        with (
            patch.object(ocr, "qwen_available", return_value=True),
            patch.object(model_runner, "verified", return_value=True),
            patch.object(model_runner, "indra", return_value="invoice") as indra,
        ):
            self.assertEqual(ocr.default_model(), "qwen-vl")
            self.assertEqual(
                ocr.recognize(Path("sample.png"), "indra"), ("invoice", "complete")
            )
            indra.assert_called_once()

    def test_missing_model_cannot_silently_switch(self):
        with (
            patch.object(ocr, "qwen_available", return_value=False),
            patch.object(model_runner, "verified", return_value=True),
            patch.object(model_runner, "indra") as indra,
        ):
            with self.assertRaisesRegex(ValueError, "Qwen3-VL"):
                ocr.recognize(Path("sample.png"), "qwen-vl")
            indra.assert_not_called()

    @unittest.skipUnless(os.getenv("DISPLAY"), "needs GTK display")
    def test_document_selector(self):
        import ai_lab as lab
        import studio_media

        class Host:
            images = lab.Lab.images
            button = lab.Lab.button
            safe = lab.Lab.safe
            busy = False
            stack = lab.Gtk.Stack()
            media_panels = {"OCR images": lab.box(True)}
            ocr_activity = ""

        host = Host()
        with (
            patch.object(studio_media, "tesseract", return_value=("tesseract", None)),
            patch.object(ocr, "qwen_available", return_value=True),
            patch.object(model_runner, "verified", return_value=False),
        ):
            page = lab.box(True)
            host.images(page)
            self.assertEqual(host.ocr_picker.get_active_id(), "tesseract")
            host.update_ocr_picker("qwen-vl")
            self.assertEqual(host.ocr_picker.get_active_text(), "Qwen3-VL 8B")
            self.assertFalse(host.ocr_picker.set_active_id("indra"))
