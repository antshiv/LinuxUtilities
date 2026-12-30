"""Run separately via xvfb-run -a /usr/bin/python3 tests/ai_studio_smoke.py."""

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def main():
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, XDG_CONFIG_HOME=home, XDG_DATA_HOME=home)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        from ai_lab import Gtk, Lab, data

        def settle():
            until = time.monotonic() + 0.30
            while time.monotonic() < until:
                Gtk.main_iteration_do(False)
                time.sleep(0.003)

        def children(w):
            yield w
            if isinstance(w, Gtk.Container):
                for child in w.get_children():
                    yield from children(child)

        data.ROOT.mkdir(parents=True)
        clip = Path(home) / "VoiceNotes/overlay_example"
        clip.mkdir(parents=True)
        recording = clip / "recording.wav"
        recording.write_bytes((Path(__file__).parent / "asr/calendar.wav").read_bytes())
        (clip / "transcript.txt").write_text("Connect to B3")
        lab = Lab()
        lab.show_all()
        settle()
        assert lab.stack.get_visible_child_name() == "Overview"
        search = next(w for w in children(lab) if isinstance(w, Gtk.SearchEntry))
        for query, n in [("ocr", 1), ("zzzzzz", 0), ("", 6)]:
            search.set_text(query)
            settle()
            assert len(lab.grid.get_children()) == n
            assert lab.empty.get_visible() == (not n)
        lab.nav["Dictation"].clicked()
        lab.ref.set_text("Connect to P3")
        settle()
        assert list(lab.replacements.values()) == ["P3"]
        assert lab.player.duration > 1 and max(lab.player.peaks) == 1
        lab.toggle_focus()
        assert not lab.sidebar.get_visible() and not lab.inspector.get_visible()
        lab.toggle_focus()
        assert lab.sidebar.get_visible() and lab.inspector.get_visible()
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        Gst.init(None)
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("sync", True)
        player = lab.player
        player.sink = sink
        player.lo, player.hi, player.position = 0.2, 1.2, 0.2
        player.toggle()
        settle()
        assert player.stream and player.position > 0.2, lab.status.get_text()
        player.toggle()
        assert not player.stream
        player.rate.set_active_id("1.5")
        player.toggle()
        for _ in range(4):
            settle()
        assert player.stream is None and player.position == player.lo
        player.reset()
        assert player.position == 0 and player.hi == player.duration
        import dataset_store
        import studio_media
        from ai_lab import read
        from gi.repository import GLib

        # A real demo asset, with deterministic OCR for runners without Tesseract.
        with (
            patch.object(studio_media, "tesseract", return_value=("demo", None)),
            patch.object(
                studio_media,
                "read_words",
                return_value=("Example\nInvoice #101\nTotal due: $25", []),
            ),
        ):
            lab.nav["OCR images"].clicked()
            for _ in range(10):
                if not lab.busy:
                    break
                settle()
            settle()
            assert lab.image == studio_media.DEMO_INVOICE
            assert "Invoice #101" in read(lab.ocr_text), lab.status.get_text()
            assert not data.examples("ocr")
            lab.ocr_text.set_text("My correction")

            def cancel():
                for dialog in Gtk.Window.list_toplevels():
                    if isinstance(dialog, Gtk.MessageDialog):
                        dialog.response(Gtk.ResponseType.CANCEL)
                return False

            GLib.timeout_add(50, cancel)
            lab.demo_invoice()
            assert read(lab.ocr_text) == "My correction"

        lab.nav["Library"].clicked()
        ui = lab.datasets_ui
        with patch.object(dataset_store, "search", return_value=([], None)) as query:
            ui.example.clicked()
            assert sum(state == "Ready" for _, state in ui.reviewed) == 3
            assert not data.examples("intent") and not query.called
            ui.local("intent")
            ui.query.set_text("my private phrase")
            ui.provider.set_visible_child_name("Hugging Face")
            # Let the worker start but switch before pumping the result callback.
            deadline = time.monotonic() + 3
            while not query.called and time.monotonic() < deadline:
                time.sleep(0.005)
            ui.provider.set_visible_child_name("Personal datasets")
            settle()
            assert query.call_args.args[1] == ""
            assert not ui.results and ui.sample.get_visible()
            assert ui.catalog.get_visible_child_name() == "local"
        lab.nav["Overview"].clicked()
        for name, link in lab.nav.items():
            link.clicked()
            assert lab.stack.get_visible_child_name() == name
        lab.nav["Overview"].clicked()
        for kind in data.KINDS:
            lab.route(kind)
            assert lab.collection.get_active_text() == kind
        lab.nav["Overview"].clicked()
        toggle = next(
            w
            for w in children(lab)
            if isinstance(w, Gtk.Button) and w.get_label() == "Inspector"
        )
        toggle.clicked()
        assert not lab.inspector.get_visible()
        toggle.clicked()
        assert lab.inspector.get_visible()
        lab.resize_text(6)
        settle()
        settle()
        assert (
            lab.sidebar.get_hadjustment().get_upper()
            <= lab.sidebar.get_allocated_width()
        )
        assert lab.layout_key[1] == 2, (
            lab.layout_key,
            lab.get_size(),
            lab.grid.get_allocated_width(),
            lab.stack.get_visible_child_name(),
        )
        lab.resize_text(-6)
        settle()
        assert lab.layout_key[1] == 3
        lab.close_lab()


if __name__ == "__main__":
    main()
