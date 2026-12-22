import sys
import tempfile
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from voice_document import markdown_text, pages, read_file


class DocumentTests(TestCase):
    def test_markdown(self):
        s = "# Getting started\n\n- Try **this** [guide](https://example.org) with `reader`.\n\n![diagram](hidden.png)\n\n```sh\necho unsafe\n```"
        clean = markdown_text(s)
        self.assertEqual(
            clean,
            "Getting started\n\nTry this guide with reader.\n\ndiagram\n\nCode block skipped.",
        )
        self.assertIn("echo unsafe", markdown_text(s, True))

    def test_table(self):
        self.assertEqual(markdown_text("|A|B|\n|-|-|\n|one|two|"), "A. B\n\none. two")

    def test_unicode_sections(self):
        words = " ".join(f"章{n}" for n in range(1000))
        parts = pages(words)
        self.assertTrue(all(0 < len(part) <= 600 for part in parts))
        self.assertEqual(" ".join(parts).split(), words.split())

    def test_reading_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "README.MD"
            path.write_text("# Title")
            self.assertEqual(read_file(path), "Title")
            path.write_bytes(b"\x00")
            with self.assertRaises(ValueError):
                read_file(path)

    def test_selection_drops_only_recognized_dictation_wrapper(self):
        from voice_document import selected_text

        wrapped = "[User request] How do I open the TTS? [End user request] [Accessibility response instruction] private file"
        self.assertEqual(selected_text(wrapped), "How do I open the TTS?")
        for raw in (
            "[User request] unfinished",
            "[User request] intro [End user request] other words",
            "[one] and [two]",
        ):
            self.assertEqual(selected_text(raw), raw)

    def test_brackets_are_spoken(self):
        from voice_document import kokoro_text

        self.assertEqual(kokoro_text("array[2]"), "array left bracket 2 right bracket")
