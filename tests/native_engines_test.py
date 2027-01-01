"""Isolated native ASR UI tests. No model, microphone or worker is exercised."""

import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import native_engines as native


class NativeDiscovery(unittest.TestCase):
    def test_read_only_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "worker").touch(mode=0o700)
            manifest = {
                "schema": "cke.native.worker.v1",
                "http": {
                    "family": "tinyasr",
                    "input_types": ["audio/wav", "audio/mpeg"],
                    "post": "/v1/audio/transcriptions",
                    "languages": ["en", "es"], "loopback": True,
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest))
            with patch.object(native, "command", side_effect=[
                f"tiny\t{d}\nlost\tMISSING\n../bad\t{d}\n",
                f"ActiveState=active\nWorkingDirectory={d}\nMainPID=872\n",
            ]) as run:
                packages, active, pid = native.discover()
            self.assertEqual([c.args for c in run.call_args_list], [("list",), ("status",)])
            self.assertEqual((active, pid), (d, "872"))
            self.assertIn("MP3", packages[0].detail)
            self.assertIn("en, es", packages[0].detail)
            self.assertFalse(packages[1].usable)
            with patch.object(native, "command", side_effect=[
                f"tiny\t{d}\n", RuntimeError("no user bus")
            ]):
                offline, service, _ = native.discover()
            self.assertTrue(offline[0].usable)
            self.assertIsNone(service)
            manifest["http"]["loopback"] = False
            (root / "manifest.json").write_text(json.dumps(manifest))
            self.assertFalse(native.describe("tiny", d).usable)


@unittest.skipUnless(os.environ.get("DISPLAY"), "requires Xvfb or a display")
class WorkerControls(unittest.TestCase):
    def test_worker_actions(self):
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk, GLib
        import engine_manager

        def wait(condition):
            deadline = time.monotonic() + 3
            while not condition():
                self.assertLess(time.monotonic(), deadline)
                GLib.MainContext.default().iteration(False)
                time.sleep(0.002)

        def widgets(widget):
            yield widget
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    yield from widgets(child)

        active = ""
        actions = []
        packages = [native.Package("nano", "/n", "Cohere 2 · nano", "WAV"),
                    native.Package("tiny", "/t", "Whisper · tiny", "WAV")]

        def command(*args):
            nonlocal active
            actions.append(args)
            if args[0] == "verify":
                raise RuntimeError("Checksum mismatch")
            active = "/n" if args[0] == "start" else ""

        with (
            patch.object(native, "discover", side_effect=lambda: (packages, active, "123")),
            patch.object(native, "command", side_effect=command),
            patch.object(engine_manager, "inventory", side_effect=OSError("isolated test")),
        ):
            win = Gtk.Window()
            win.set_default_size(1140, 720)
            root = engine_manager.panel(Gtk, GLib, win, self.fail)
            win.add(root)
            win.show_all()
            try:
                def rows():
                    return [w for w in widgets(root) if hasattr(w, "package")]

                def text(value):
                    return any(isinstance(w, Gtk.Label) and value in w.get_text()
                               for w in widgets(root))

                wait(lambda: len(rows()) == 2)
                nano, tiny = rows()
                combo = next(w for w in widgets(root) if isinstance(w, Gtk.ComboBoxText))
                combo.set_active(len(combo.get_model()) - 1)
                self.assertEqual(combo.get_active_text(), "Native ASR")
                self.assertTrue(nano.get_child_visible())
                self.assertFalse(any(w.get_child_visible() for w in widgets(root)
                                     if isinstance(w, Gtk.ListBoxRow) and hasattr(w, "key")))
                nano.verify.clicked()
                self.assertFalse(nano.is_sensitive())
                wait(lambda: text("Checksum mismatch"))
                nano.toggle.clicked()
                wait(lambda: nano.toggle.get_label() == "Stop")
                self.assertTrue(text("PID 123"))
                self.assertFalse(tiny.toggle.is_sensitive())
                nano.toggle.clicked()
                wait(lambda: tiny.toggle.is_sensitive())
                self.assertEqual(actions, [
                    ("verify", "nano"), ("start", "nano", "18086"), ("stop", "nano"),
                ])
            finally:
                win.destroy()
