"""Run with xvfb-run -a /usr/bin/python3 tests/training_studio_smoke.py and a local CKE build."""

import os
import sys
import tempfile
import time
from pathlib import Path


def main():
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    sys.path.insert(0, str(scripts))
    engine = os.getenv(
        "LINUXUTILS_CKE_ROOT", str(scripts.parents[1] / "C-Kernel-Engine")
    )
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(
            HOME=home,
            XDG_DATA_HOME=home,
            XDG_CONFIG_HOME=home,
            LINUXUTILS_CKE_ROOT=engine,
        )
        from ai_lab import Gtk, Lab, data
        from studio_metrics import predict, read_model, run_training

        data.ROOT.mkdir(parents=True)
        current = data.ROOT / "intent.npz"
        candidate = data.ROOT / "intent-candidate.npz"

        def open_lab():
            app = Lab()
            app.show_all()
            app.nav["Train"].clicked()
            assert app.has_engine, "Missing CKE CPU library"
            return app

        def walk(widget):
            yield widget
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    yield from walk(child)

        def click(title):
            btn = next(
                w
                for w in walk(lab.stack.get_visible_child())
                if isinstance(w, Gtk.Button) and w.get_label() == title
            )
            assert btn.get_sensitive(), title
            btn.clicked()
            start = time.monotonic()
            while lab.busy and time.monotonic() - start < 10:
                Gtk.main_iteration_do(False)
                time.sleep(0.002)
            assert not lab.busy

        lab = open_lab()
        click("Train command model")
        assert not current.exists()
        assert read_model(candidate)["history"][-1]["step"] == 100
        click("Use candidate")
        saved = current.read_bytes()
        data.approve("intent", None, "window", "show my purple window")
        widgets = list(walk(lab.stack.get_visible_child()))
        mode = next(
            w
            for w in widgets
            if isinstance(w, Gtk.ComboBoxText) and w.get_active_text() == "Simple"
        )
        mode.set_active(1)
        spin = next(w for w in widgets if isinstance(w, Gtk.SpinButton))
        spin.set_value(50)
        click("Train command model")
        assert current.read_bytes() == saved
        metrics = read_model(candidate)
        assert metrics["history"][-1]["samples"] == 37
        assert metrics["history"][-1]["step"] == 50
        assert abs(metrics["history"][-1]["validation"] - metrics["validation"]) < 1e-5
        assert predict(candidate, "show my purple window") == "window"
        lab.close_lab()
        lab.destroy()
        lab = open_lab()
        click("Keep saved")
        assert not candidate.exists() and current.read_bytes() == saved
        try:
            run_training(
                Path(home) / "missing.so", candidate, 100, 0.04, False, lambda _: None
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Expected missing kernel library to fail")
        assert not candidate.exists() and current.read_bytes() == saved
        lab.close_lab()


if __name__ == "__main__":
    main()
