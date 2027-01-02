"""Defaults and task switching, without screen capture or network calls."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import engine_manager as manager
import engine_deploy
import native_engines
import screen_ocr


class Defaults(unittest.TestCase):
    def test_reader_precedence(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(engine_deploy, "CONFIG", Path(tmp)),
            patch.dict(os.environ, {}, clear=True),
        ):
            self.assertEqual(manager.reader_destination(), "This computer")
            (Path(tmp) / "reader-host").write_text("p3\n")
            self.assertEqual(manager.reader_destination(), "p3")
            os.environ["LINUXUTILS_KOKORO_SSH_HOST"] = "user@ryzen"
            self.assertEqual(manager.reader_destination(), "ryzen")
            os.environ["LINUXUTILS_KOKORO_SSH_HOST"] = ""
            self.assertEqual(manager.reader_destination(), "This computer")

    def test_ocr_precedence(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(screen_ocr, "ENGINE", Path(tmp)),
            patch.object(screen_ocr, "MODEL", Path(tmp)),
            patch.object(manager.model_runner, "verified", return_value=False) as indra,
        ):
            self.assertIsNone(screen_ocr.default_model())
            indra.return_value = True
            self.assertEqual(screen_ocr.default_model(), "indra")
            for filename in [
                ".venv/bin/python",
                "version/v8/scripts/run_multimodal_bridge_v8.py",
                "Qwen3VL-8B-Instruct-Q4_K_M.gguf",
                "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf",
            ]:
                path = Path(tmp) / filename
                path.parent.mkdir(exist_ok=True, parents=True)
                path.touch()
            self.assertEqual(screen_ocr.default_model(), "qwen-vl")

    @unittest.skipUnless(os.environ.get("DISPLAY"), "requires a display")
    def test_switching(self):
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk

        def widgets(widget):
            yield widget
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    yield from widgets(child)

        with (
            patch.object(
                manager,
                "task_defaults",
                return_value=dict(whisper=True, reader="p3", ocr="indra"),
            ),
            patch.object(engine_deploy, "preference", return_value={}),
            patch.object(native_engines.Workers, "refresh"),
            patch.object(manager, "inventory", return_value={}),
        ):
            win = Gtk.Window()
            self.addCleanup(win.destroy)
            root = manager.panel(Gtk, GLib, win, self.fail)
            win.add(root)
            win.show_all()
            buttons = {
                w.get_label(): w for w in widgets(root) if isinstance(w, Gtk.Button)
            }
            group = next(w for w in widgets(root) if isinstance(w, Gtk.ComboBoxText))

            def shown(text):
                return any(
                    isinstance(w, Gtk.Label) and w.get_mapped() and text in w.get_text()
                    for w in widgets(root)
                )

            buttons["Read aloud"].clicked()
            self.assertTrue(shown("Kokoro 82M    /    p3"))
            self.assertFalse(buttons["Test Whisper"].get_mapped())
            group.set_active(
                next(i for i, r in enumerate(group.get_model()) if r[0] == "OCR")
            )
            self.assertTrue(shown("Start + Shift + O"))
            self.assertTrue(shown("Indra Tiny    /    This computer"))
            buttons["Dictation"].clicked()
            self.assertTrue(shown("Start + V"))
            self.assertTrue(buttons["Test Whisper"].get_mapped())
            buttons["All tasks"].clicked()
            search = next(w for w in widgets(root) if isinstance(w, Gtk.SearchEntry))
            search.set_text("kokoro 82m")
            search.emit("search-changed")
            self.assertTrue(shown("Reader default"))
            self.assertFalse(shown("Start + V"))
