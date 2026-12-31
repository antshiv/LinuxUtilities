"""Training measurements for the local command preview."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cairo
import gi
import numpy as np

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
from train_voice_intents import evaluate, tokens


def supports_intent_training(path):
    """Check the three required kernel exports outside the GUI process."""
    if not path.is_file():
        return False
    probe = (
        "import ctypes, sys; lib = ctypes.CDLL(sys.argv[1]); "
        "lib.gemm_nn_simd, lib.softmax_cross_entropy_loss, lib.adamw_update_f32"
    )
    try:
        return (
            subprocess.run(
                [sys.executable, "-I", "-c", probe, str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def read_model(path):
    if not path.exists():
        return None
    with np.load(path, allow_pickle=False) as m:
        metrics = evaluate(m["weights"], m["labels"], m["vocabulary"])
        metrics["history"] = json.loads(str(m["history"])) if "history" in m else []
        return metrics


def predict(path, phrase):
    if not path.exists():
        raise ValueError("Train or select an available model first.")
    with np.load(path, allow_pickle=False) as m:
        known = set(tokens(phrase))
        features = [float(word in known) for word in m["vocabulary"]]
        if not any(features):
            raise ValueError("No familiar words. Try another phrase.")
        return str(m["labels"][(np.asarray(features + [1.0]) @ m["weights"]).argmax()])


def run_training(library, candidate, steps, rate, personal, emit, snapshot=None):
    with tempfile.TemporaryDirectory(dir=candidate.parent) as folder:
        path = Path(folder)
        target = path / "model.npz"
        progress = path / "metrics.jsonl"
        cmd = [
            sys.executable,
            str(Path(__file__).with_name("train_voice_intents.py")),
            "--library",
            str(library),
            "--steps",
            str(steps),
            "--rate",
            str(rate),
            "--progress",
            str(progress),
            "--output",
            str(target),
        ]
        if snapshot:
            cmd.extend(["--snapshot", str(snapshot)])
        elif personal:
            cmd.append("--personal")
        with (
            (path / "log").open("w+") as log,
            (path / "error").open("w+") as error,
            subprocess.Popen(
                cmd,
                stdout=log,
                stderr=error,
                env=dict(os.environ, OMP_NUM_THREADS="1", CK_NUM_THREADS="1"),
            ) as proc,
        ):
            end = time.monotonic() + 90
            count = 0
            try:
                while proc.poll() is None:
                    if time.monotonic() > end:
                        raise TimeoutError("Training exceeded 90 seconds.")
                    if progress.exists():
                        lines = progress.read_text().split("\n")[:-1]
                        if len(lines) > count:
                            emit([json.loads(line) for line in lines])
                            count = len(lines)
                    time.sleep(0.025)
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode:
                error.seek(0)
                raise ValueError("Training failed. " + error.read()[-170:])
            result = read_model(target)
            if not result or result["history"][-1]["step"] != steps:
                raise ValueError("Incomplete run")
            log.seek(0)
            log_path = path / "report"
            log_path.write_text(log.read())
            target.replace(candidate)
            log_path.replace(candidate.parent / "intent-result.txt")


class Plot(Gtk.DrawingArea):
    def __init__(self, metric):
        super().__init__()
        self.metric = metric
        self.history = []
        self.set_size_request(200, 146)
        self.connect("draw", self.paint)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self.tooltip)

    def tooltip(self, widget, x, _y, keyboard, tooltip):
        if not self.history:
            return False
        step = (
            (x - 43)
            * self.history[-1]["steps"]
            / max(1, widget.get_allocated_width() - 56)
        )
        sample = (
            self.history[-1]
            if keyboard
            else min(self.history, key=lambda r: abs(r["step"] - step))
        )
        tooltip.set_text(
            f"Step {sample['step']}  ·  Train {sample['loss']:.4f}  ·  Held out {sample['validation']:.4f}  ·  Accuracy {sample['accuracy']:.1f}%"
        )
        return True

    def set_data(self, history, baseline):
        self.history = history
        self.baseline = baseline
        self.queue_draw()

    def paint(self, widget, c):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        c.set_font_size(12)
        left, right, bottom, top = 43, w - 13, h - 24, 12
        loss = self.metric == "loss"
        high = (
            max([1] + [max(r["loss"], r["validation"]) for r in self.history])
            if loss
            else 100
        )
        for i in range(5):
            y = top + (bottom - top) * i / 4
            c.set_source_rgb(0.20, 0.26, 0.36)
            c.set_line_width(0.7)
            c.move_to(left, y)
            c.line_to(right, y)
            c.stroke()
            c.set_source_rgb(0.65, 0.73, 0.84)
            c.move_to(3, y + 4)
            c.show_text(f"{high * (1 - i / 4):.2f}" if loss else f"{100 - i * 25}%")
        if not self.history:
            c.move_to(left + 12, (bottom + top) / 2)
            c.show_text("No training history yet")
            return
        last = self.history[-1]
        for i in range(5):
            c.move_to(left + (right - left - 22) * i / 4, h - 5)
            c.show_text(str(round(last["steps"] * i / 4)))

        def line(rows, key, color, dashed):
            points = [
                (
                    left + (right - left) * r["step"] / r["steps"],
                    bottom - (bottom - top) * r[key] / high,
                )
                for r in rows
            ]
            c.move_to(*points[0])
            for pt in points[1:]:
                c.line_to(*pt)
            if not dashed:
                c.save()
                path = c.copy_path()
                c.line_to(points[-1][0], bottom)
                c.line_to(points[0][0], bottom)
                c.close_path()
                grad = cairo.LinearGradient(0, top, 0, bottom)
                grad.add_color_stop_rgba(0, *color, 0.33)
                grad.add_color_stop_rgba(1, *color, 0.02)
                c.set_source(grad)
                c.fill()
                c.restore()
                c.append_path(path)
            c.set_source_rgb(*color)
            c.set_dash([5, 4] if dashed else [])
            c.set_line_width(1.6 if dashed else 2.4)
            c.stroke()
            c.arc(*points[-1], 3.4, 0, 6.284)
            c.fill()

        line(
            self.history,
            self.metric,
            (0.26, 0.86, 0.99) if loss else (0.64, 0.55, 1),
            False,
        )
        if loss:
            line(self.history, "validation", (1, 0.62, 0.48), True)
        elif self.baseline:
            y = 100 * self.baseline["correct"] / self.baseline["total"]
            line(
                [{"step": i, "steps": 1, "accuracy": y} for i in (0, 1)],
                "accuracy",
                (1, 0.62, 0.48),
                True,
            )
