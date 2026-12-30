"""Local fixtures for document labels and recording diagnostics."""

import json
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ai_lab_data as data
import studio_media as media


class MediaTests(unittest.TestCase):
    def test_demo_document(self):
        self.assertTrue(media.DEMO_INVOICE.read_bytes().startswith(b"\x89PNG"))
        boxes = [
            (0, 0, 1, 1, 95, w)
            for w in ["Invoice", "#9412", "Total", "due:", "$1,365.00"]
        ]
        self.assertEqual(list(media.field_words(boxes, "9412")), [1])
        self.assertEqual(list(media.field_words(boxes, "$1,365.00")), [4])
        self.assertFalse(media.field_words(boxes, "missing"))
        self.assertFalse(media.field_words(boxes, ""))

    def test_invoice(self):
        labels = media.invoice(
            "North Wind\nInvoice #901\nDate: June 1\nSubtotal: $18\nGST: $1\nTotal due: $19"
        )
        self.assertEqual(
            labels,
            {
                "Company": "North Wind",
                "Invoice number": "901",
                "Date": "June 1",
                "Subtotal": "$18",
                "Tax": "$1",
                "Total due": "$19",
            },
        )
        self.assertEqual(media.invoice("Notes")["Total due"], "")

    def test_words(self):
        output = "header\n5\t1\t2\t1\t1\t1\t2\t3\t4\t5\t79.7\tHello\n5\t1\t2\t1\t2\t1\t2\t7\t4\t5\t93.4\tWorld"
        with patch.object(media.sp, "check_output", return_value=output):
            text, boxes = media.read_words(Path("demo.png"))
        self.assertEqual(text, "Hello\nWorld")
        self.assertEqual(boxes[0], (2, 3, 4, 5, 79.7, "Hello"))

    def test_full_scale_and_metadata(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(data, "ROOT", Path(tmp) / "samples"),
        ):
            source = Path(tmp) / "audio.wav"
            with wave.open(str(source), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(bytes.fromhex("0080 ff7f") + bytes(31996))
            stats = media.audio_stats(source)
            self.assertEqual(stats["seconds"], 1)
            self.assertEqual(stats["full_scale_samples"], 2)
            self.assertEqual(stats["peak_db"], 0)
            data.approve("voice", source, "", "Sample", stats)
            target = Path(tmp) / "samples.zip"
            data.export("voice", target)
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(
                    json.loads(archive.read("examples.jsonl"))["metadata"], stats
                )

    def test_empty_preview(self):
        with self.assertRaises(ValueError):
            media.synthesize("  ", Path("."))
