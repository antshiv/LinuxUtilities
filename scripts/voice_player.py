#!/usr/bin/python3
"""Large-print X11 selection reader with verified CKE Kokoro audio."""

import argparse
import socket
import time
import shutil
import contextlib
import textwrap
from voice_cadence import smooth
from voice_document import read_file, pages, selected_text, kokoro_text
from summary_script_player import checked_cues
import array
import bisect
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import uuid
import wave

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gst", "1.0")
from gi.repository import Gtk, Gst, Gdk, GLib, Pango
from cke_summary_reader import speech_command, play_stream, assemble_wav

SPEEDS = (0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3)
CONFIG = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "linuxutilities"
CSS = b"""
window {background:linear-gradient(145deg,#0e252f,#13192c 45%,#241b37);color:#f8faff;border:2px solid #53dad9;}
label,button {font: 19px 'DejaVu Sans';color:#f6f7ff;}
#brand {font: bold 31px Oswald;}
#status {color:#71f9d9;}
button {background:#202941;border:1px solid #414e69;border-radius:13px;padding:7px 13px;}
button:hover,button:focus {border-color:#70f6ff;background:#344360;}
button.chosen label, button#play label {color:#061932; font-weight:bold;}
button.chosen,button#play {background:#60e7ed;color:#081828;font-weight:bold;}
button label {font-weight:bold;}
button.row label {font-weight:normal;}
button#stop {background:#ff897c; border-color:#ffaba1;}
button#stop label {color:#260b12;font-size:22px;}
button#play label {font-size:23px;}
button:focus {border:2px solid white;}
button.row {box-shadow:none;background:transparent;border:1px solid transparent;}
button.row:hover,button.row:focus {border-color:#699dd0;}
button.current {background:#104b50;border-color:#2de8d7;}
#time {color:#9deee8;font: bold 19px monospace;}
scrollbar slider {min-width:22px;background:#829abd;}
"""


def clock(t):
    return "%02d:%02d" % divmod(int(max(0, t)), 60)


def peaks(path):
    with wave.open(str(path)) as f:
        count = f.getnframes()
        step = max(1, math.ceil(count / 180))
        data = [
            max(map(abs, array.array("h", f.readframes(step))), default=0)
            for _ in range(math.ceil(count / step))
        ]
        return count / f.getframerate(), [x / max(1, max(data)) for x in data]


def button(box, label, action):
    b = Gtk.Button(label=label)
    b.connect("clicked", lambda *_: action())
    box.pack_start(b, False, False, 0)
    return b


def row(box):
    h = Gtk.Box(spacing=9)
    box.pack_start(h, False, False, 0)
    return h


def label(box, text, name="", expand=False):
    l = Gtk.Label(label=text, xalign=0)
    l.set_name(name)
    box.pack_start(l, expand, expand, 0)
    return l


def stop_readers():
    # Each instance owns a private socket. Never kill another media player.
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.setblocking(False)
        (Path(GLib.get_user_runtime_dir()) / "antshiv-reader-stop").touch()
        for sock in Path(GLib.get_user_runtime_dir()).glob("antshiv-reader-*/control"):
            with contextlib.suppress(OSError):
                client.sendto(b"stop", str(sock))


class SpeechTextError(ValueError):
    pass


class Player:
    def __init__(self, source, folder, host):
        self.parts = pages(source)
        self.part = 0
        self.source = self.parts[0]
        self.engine = "Kokoro"
        self.cached = False
        self.host = host
        self.folder = folder
        self.duration = self.pos = 0
        self.rate = 1.25
        self.font = 36
        try:
            prefs = json.loads((CONFIG / "reader.json").read_text())
            self.font = max(24, min(80, int(prefs["font"])))
            if prefs["rate"] in SPEEDS:
                self.rate = prefs["rate"]
        except (OSError, ValueError, TypeError, KeyError):
            pass
        self.follow = True
        self.active = -1
        self.playing = self.ready = self.closed = self.loading = False
        self.offline_requested = False
        self.proc = None
        self.audio = Gst.ElementFactory.make("playbin")
        # The desktop package ships pulsesink for PipeWire-Pulse and PulseAudio.
        # Avoid autoaudiosink probing unrelated native backends without a session.
        sink = Gst.ElementFactory.make("pulsesink")
        tempo = Gst.ElementFactory.make("scaletempo")
        if self.audio is None or sink is None or tempo is None:
            raise SystemExit("Install the GStreamer playback, PulseAudio and audio effects plugins.")
        try:
            if sink.set_state(Gst.State.READY) == Gst.StateChangeReturn.FAILURE:
                raise SystemExit("Audio unavailable. Start PipeWire-Pulse or PulseAudio and retry.")
        finally:
            sink.set_state(Gst.State.NULL)
        self.audio.props.audio_sink = sink
        self.audio.props.audio_filter = tempo
        bus = self.audio.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self.message)
        self.win = Gtk.Window(title="Antshiv Voice Reader")
        self.win.set_keep_above(True)
        self.win.stick()
        self.win.connect("window-state-event", self.window_state)
        self.win.set_position(Gtk.WindowPosition.CENTER)
        self.win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.win.set_default_size(1190, 840)
        self.win.connect("key-press-event", self.key)
        self.win.connect("destroy", self.close)
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.win.get_screen(), style, 800)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
        self.win.add(box)
        top = row(box)
        logo = Gtk.DrawingArea()
        logo.set_size_request(46, 46)

        def draw_logo(widget, c):
            c.set_source_rgb(0.92, 1, 1)
            for x, y in [
                (2, 41),
                (23, 4),
                (44, 41),
                (23, 26),
                (16, 33),
                (23, 18),
                (10, 41),
            ]:
                c.line_to(x, y)
            c.close_path()
            c.fill()

        logo.connect("draw", draw_logo)
        top.pack_start(logo, False, False, 0)
        label(top, "ANTSHIV VOICE", "brand", True)
        self.status = label(top, "CKE Kokoro  ·  " + (host or "Local"), "status")
        button(top, "− Text", lambda: self.zoom(-4))
        button(top, "+ Text", lambda: self.zoom(4))
        self.follow_btn = button(top, "Following", self.resume)
        button(top, "■  Stop", self.win.destroy).set_name("stop")
        tools = row(box)
        button(tools, "Open file…", self.open_file)
        self.clipboard_button = button(tools, "Use clipboard", self.use_clipboard)
        self.voices = Gtk.ComboBoxText()
        self.voices.append_text("Kokoro · " + (host or "local"))
        self.espeak = shutil.which("espeak-ng") or next(
            (
                str(p)
                for p in [Path.home() / ".local/bin/espeak-ng"]
                if os.access(p, os.X_OK)
            ),
            None,
        )
        if self.espeak:
            self.voices.append_text("eSpeak NG · offline")
        self.parallel_config = None
        self.parallel = False
        settings = CONFIG / "kokoro-parallel.json"
        if settings.is_file():
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                cfg = json.loads(settings.read_text())
                if cfg["planner"] == host and cfg["renderer"] and cfg["plan_command"]:
                    self.voices.append_text(
                        "Kokoro · " + host + " + " + cfg["renderer"]
                    )
                    self.parallel_config = cfg
        self.voices.set_active(0)
        self.voices.connect("changed", self.voice_changed)
        tools.pack_start(self.voices, False, False, 0)
        self.pageinfo = label(tools, "", "time", True)
        self.prevpart = button(tools, "‹ Section", lambda: self.section(-1))
        self.nextpart = button(tools, "Section ›", lambda: self.section(1))
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box.pack_start(self.scroll, True, True, 0)
        self.lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.scroll.add(self.lines)
        self.scroll.connect("scroll-event", self.wheel)
        self.scroll.get_vscrollbar().connect(
            "button-press-event", lambda *_: self.manual()
        )
        self.wave = Gtk.DrawingArea()
        self.wave.set_size_request(-1, 62)
        self.wave.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.wave.connect("draw", self.draw)
        self.wave.connect(
            "button-press-event",
            lambda w, e: self.seek(self.duration * e.x / w.get_allocated_width()),
        )
        box.pack_start(self.wave, False, False, 0)
        info = row(box)
        self.time = label(
            info, "Scroll to read   ·   Ctrl + / −  Text size", "time", True
        )
        self.left = label(info, "")
        self.smoothing = os.environ.get("ANTSHIV_RAW_PAUSES") != "1"
        self.compare = button(info, "Use original pauses", self.compare_pauses)
        self.compare.set_no_show_all(True)
        self.compare.set_tooltip_text(
            "P switches between shorter and original pauses at this phrase"
        )
        self.quick = button(info, "Play offline now", self.play_offline)
        self.quick.set_no_show_all(True)
        self.quick.set_tooltip_text(
            "Cancel Kokoro and read this section locally with eSpeak NG"
        )
        self.controls = row(box)
        self.controls.set_halign(Gtk.Align.CENTER)
        button(self.controls, "◀ Phrase", lambda: self.jump(-1))
        button(self.controls, "−10 s", lambda: self.seek(self.pos - 10))
        self.play = button(self.controls, "Read aloud", self.toggle)
        self.play.set_name("play")
        button(self.controls, "+10 s", lambda: self.seek(self.pos + 10))
        button(self.controls, "Phrase ▶", lambda: self.jump(1))
        speeds = row(box)
        speeds.set_halign(Gtk.Align.CENTER)
        self.buttons = {
            n: button(speeds, f"{n:g}×", lambda n=n: self.speed(n)) for n in SPEEDS
        }
        self.speed(self.rate)
        label(
            row(box),
            "Space   Play / pause      •      F   Follow      •      Esc   Stop      •      Super + Alt + X   Stop anywhere",
            "",
            True,
        ).set_xalign(0.5)
        self.fill(
            [
                (
                    0,
                    self.source
                    or "Highlight text, then press Super + A. If nothing appears, copy the text and choose Use clipboard.",
                )
            ]
        )
        self.play.set_sensitive(bool(source))
        if source and host and host != "Demo":
            self.left.set_text("Space to read aloud via " + host)
        if not source:
            self.left.set_text("No selection")
        self.win.set_role("voice-reader")
        self.wave.get_accessible().set_name("Waveform. Use arrow keys to seek.")
        self.play.get_accessible().set_name("Play or pause narration")
        self.update_tools()
        self.win.show_all()
        self.play.grab_focus()
        GLib.timeout_add(100, self.tick)

    def window_state(self, win, event):
        if event.new_window_state & Gdk.WindowState.ICONIFIED and self.playing:
            self.set_playing(False)
        return False

    def update_tools(self):
        self.pageinfo.set_text(
            f"Section {self.part + 1} / {len(self.parts)}"
            if len(self.parts) > 1
            else ""
        )
        self.clipboard_button.set_sensitive(not self.loading)
        self.prevpart.set_sensitive(not self.loading and self.part > 0)
        self.nextpart.set_sensitive(
            not self.loading and self.part + 1 < len(self.parts)
        )
        self.voices.set_sensitive(not self.loading and not self.cached)

    def voice_changed(self, combo):
        if self.cached:
            return
        self.parallel = bool(
            self.parallel_config and combo.get_active() == 1 + int(bool(self.espeak))
        )
        self.engine = (
            "eSpeak NG" if self.espeak and combo.get_active() == 1 else "Kokoro"
        )
        self.section(0)

    def section(self, step):
        if self.loading or not 0 <= self.part + step < len(self.parts):
            return
        self.audio.set_state(Gst.State.NULL)
        self.part += step
        self.duration = self.pos = 0
        self.active = -1
        self.bars = [0] * 120
        self.playing = self.ready = False
        self.source = self.parts[self.part]
        self.fill([(0, self.source)])
        self.scroll.get_vadjustment().set_value(0)
        self.resume()
        self.wave.queue_draw()
        self.time.set_text("Space to read aloud")
        self.left.set_text(
            "Offline" if self.engine != "Kokoro" else "CKE · " + (self.host or "Local")
        )
        if self.parallel:
            self.left.set_text(
                "Send to "
                + self.parallel_config["planner"]
                + " and "
                + self.parallel_config["renderer"]
            )
        self.status.set_text("Ready")
        self.quick.hide()
        self.compare.hide()
        self.play.set_label("Read aloud")
        self.play.set_sensitive(bool(self.source))
        self.update_tools()

    def use_clipboard(self):
        if self.loading:
            return
        text = (
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
        ).strip()
        if not text:
            self.left.set_text("No text on the clipboard")
            return
        self.parts = pages(selected_text(text))
        self.part = 0
        self.cached = False
        self.section(0)
        self.play.grab_focus()

    def open_file(self):
        if self.loading:
            self.left.set_text("Wait for audio or press Stop")
            return
        if self.playing:
            self.set_playing(False)
        dialog = Gtk.FileChooserDialog(
            title="Read Markdown or text",
            transient_for=self.win,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons(
            "Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK
        )
        code = Gtk.CheckButton(label="Include code blocks")
        dialog.set_extra_widget(code)
        code.show()
        try:
            if dialog.run() == Gtk.ResponseType.OK:
                doc = read_file(dialog.get_filename(), code.get_active())
                self.parts = pages(doc)
                self.part = 0
                self.cached = False
                self.section(0)
        except (OSError, ValueError):
            self.left.set_text("Choose a UTF-8 text file under 2 MB")
        finally:
            dialog.destroy()

    def fill(self, cues):
        self.cues = cues
        for child in self.lines.get_children():
            child.destroy()
        self.rows = []
        self.texts = []
        for t, words in cues:
            b = Gtk.Button()
            b.get_style_context().add_class("row")
            b.connect("clicked", lambda _, n=t: self.seek(n))
            h = Gtk.Box(spacing=22)
            b.add(h)
            if self.duration:
                label(h, clock(t), "time")
            l = label(h, words.strip(), "", True)
            l.set_line_wrap(True)
            l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            l.set_max_width_chars(1)
            l.set_selectable(False)
            self.lines.pack_start(b, False, False, 0)
            self.rows.append(b)
            self.texts.append(l)
        self.zoom(0)
        self.lines.show_all()

    def zoom(self, d):
        self.font = max(24, min(80, self.font + d))
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_size_new_absolute(self.font * Pango.SCALE))
        for l in self.texts:
            l.set_attributes(attrs)
        if self.follow:
            GLib.timeout_add(100, self.center)

    def manual(self):
        self.follow = False
        self.follow_btn.set_label("Follow voice")
        return False

    def wheel(self, _, e):
        if e.state & Gdk.ModifierType.CONTROL_MASK:
            self.zoom(
                4 if e.direction == Gdk.ScrollDirection.UP or e.delta_y < 0 else -4
            )
            return True
        return self.manual()

    def resume(self):
        self.follow = True
        self.follow_btn.set_label("Following")
        self.center()

    def center(self):
        if self.active >= 0 and self.follow:
            a = self.scroll.get_vadjustment()
            r = self.rows[self.active].get_allocation()
            a.set_value(max(0, r.y - max(0, (a.get_page_size() - r.height) / 2)))
        return False

    def draw(self, w, c):
        width = w.get_allocated_width()
        bars = getattr(self, "bars", [0] * 120)
        c.set_line_width(max(2, width / len(bars) * 0.56))
        c.set_line_cap(1)
        for i, v in enumerate(bars):
            x = width * (i + 0.5) / len(bars)
            c.set_source_rgb(
                *(
                    (0.24, 0.94, 0.88)
                    if i * self.duration < self.pos * len(bars)
                    else (0.55, 0.56, 0.73)
                )
            )
            c.move_to(x, 29 - 24 * v)
            c.line_to(x, 33 + 24 * v)
            c.stroke()

    def offline(self):
        path = self.folder / "offline.wav"
        cues = []
        with wave.open(str(path), "wb") as out:
            out.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            for line in textwrap.wrap(self.source, 80):
                if self.closed:
                    return
                part = self.folder / "part.wav"
                with subprocess.Popen(
                    [self.espeak, "-v", "en-us", "-w", str(part), "--stdin"],
                    stdin=subprocess.PIPE,
                ) as p:
                    self.proc = p
                    p.communicate(line.encode(), timeout=30)
                    if p.returncode:
                        raise ValueError()
                with wave.open(str(part)) as w:
                    if w.getparams()[:3] != (1, 2, 22050):
                        raise ValueError()
                    cues.append((out.getnframes() / 22050, line))
                    out.writeframes(w.readframes(w.getnframes()))
        return self.load, (path, cues, True)

    def play_offline(self):
        self.quick.hide()
        if self.loading:
            self.offline_requested = True
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
        else:
            self.start_offline()

    def start_offline(self):
        self.offline_requested = False
        self.loading = False
        self.voices.set_active(1)
        self.toggle()

    def finish_generation(self, callback, *args):
        if self.closed:
            return
        if self.offline_requested:
            self.start_offline()
        else:
            callback(*args)

    def generate(self):
        callback = self.error
        args = ()
        try:
            callback, args = self.synthesize()
        except SpeechTextError:
            args = ("Text rejected", "Try offline speech or a shorter passage")
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
            wave.Error,
            EOFError,
        ):
            args = (
                "Speech failed",
                "Check the Kokoro connection"
                if self.engine == "Kokoro"
                else "Check eSpeak NG",
            )
        finally:
            self.proc = None
            GLib.idle_add(self.finish_generation, callback, *args)

    def parallel_command(self, spoken, ident):
        cfg = self.parallel_config
        ssh = [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            "-o",
            "ServerAliveInterval=10",
            "-o",
            "ServerAliveCountMax=2",
            "--",
        ]
        with subprocess.Popen(
            [*ssh, cfg["planner"], cfg["plan_command"]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            self.proc = proc
            if self.closed or self.offline_requested:
                proc.terminate()
                raise ValueError("Cancelled")
            output, _ = proc.communicate(spoken.encode())
            if proc.returncode:
                raise ValueError("Planner unavailable")
        plan = json.loads(output)
        if plan.get("error") == "TextPlanError":
            raise SpeechTextError()
        if plan["source_text"] != spoken:
            raise ValueError("Incorrect speech source")
        plan["id"] = ident
        return [
            *ssh,
            cfg["renderer"],
            "timeout 300 python3 ~/.local/share/linuxutilities/kokoro_parallel.py render",
        ], json.dumps(plan).encode()

    def synthesize(self):
        if self.engine == "eSpeak NG":
            return self.offline()
        ident = "reader-" + uuid.uuid4().hex
        spoken = kokoro_text(self.source)
        cmd, payload = (
            self.parallel_command(spoken, ident)
            if self.parallel
            else speech_command(spoken, ident)
        )
        with subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as p:
            self.proc = p
            if self.closed or self.offline_requested:
                p.terminate()
                return
            p.stdin.write(payload)
            p.stdin.close()

            def responses():
                for line in p.stdout:
                    event = json.loads(line)
                    if event.get("id") == ident and event.get("type") == "error":
                        if event.get("detail") == "TextPlanError":
                            raise SpeechTextError()
                        raise ValueError("CKE synthesis failed")
                    if event.get("type") == "chunk":
                        self.pending_end = event.get("source_end")
                    yield line

            def progress(data):
                self.samples += len(data) // 2
                self.progress = int(100 * self.pending_end / len(spoken))

            events = play_stream(responses(), spoken, ident, progress)
            if p.wait():
                raise ValueError()
        records = [json.loads(line) for line in events.splitlines()]
        path = self.folder / "selection.wav"
        assemble_wav(records, path)
        cues = [
            (r["audio_start_sample"] / 24000, r["source_text"]) for r in records[1:-1]
        ]
        return self.load, (path, cues, True)

    def error(self, title="Audio unavailable", hint="Check your playback device"):
        if self.closed:
            return
        self.loading = self.ready = self.playing = False
        self.audio.set_state(Gst.State.NULL)
        self.update_tools()
        self.quick.set_visible(
            bool(self.espeak and self.engine == "Kokoro" and not self.cached)
        )
        self.play.set_label("Retry")
        self.time.set_text("Choose another voice or retry")
        self.left.set_text(hint)
        self.status.set_text(title)

    def compare_pauses(self):
        if not self.ready or not self.compare.get_visible():
            return
        self.smoothing = not self.smoothing
        phrase = max(0, self.active)
        autoplay = self.playing
        self.audio.set_state(Gst.State.NULL)
        self.ready = self.playing = False
        self.active = -1
        self.load(*self.original, autoplay, phrase)

    def load(self, path, cues, autoplay, phrase=0):
        if self.closed:
            return
        self.quick.hide()
        self.original = (path, cues)
        self.compare.set_visible(
            self.engine == "Kokoro"
            and len(cues) > 1
            and os.environ.get("ANTSHIV_RAW_PAUSES") != "1"
        )
        self.compare.set_label(
            "Use original pauses" if self.smoothing else "Use shorter pauses"
        )
        if self.engine == "Kokoro" and self.smoothing:
            path, cues = smooth(path, cues, self.folder / "cadence.wav")
        self.start_at = cues[phrase][0]
        self.duration, self.bars = peaks(path)
        self.fill(cues)
        self.audio.props.uri = path.resolve().as_uri()
        self.autoplay = autoplay
        self.audio.set_state(Gst.State.PAUSED)
        self.wave.queue_draw()

    def message(self, bus, m):
        if self.closed:
            return
        if m.type == Gst.MessageType.ERROR:
            self.error()
        elif m.type == Gst.MessageType.ASYNC_DONE and not self.ready and self.duration:
            self.ready = True
            self.loading = False
            self.seek(self.start_at)
            self.update_tools()
            self.set_playing(
                self.autoplay
                and not (self.win.get_window().get_state() & Gdk.WindowState.ICONIFIED)
            )
        elif m.type == Gst.MessageType.EOS:
            self.set_playing(False)
            if self.part + 1 < len(self.parts):
                self.section(1)
                self.toggle()
            else:
                self.seek(0)

    def set_playing(self, on):
        self.playing = on
        self.audio.set_state(Gst.State.PLAYING if on else Gst.State.PAUSED)
        self.status.set_text("Playing" if on else "Paused")
        self.play.set_label("Ⅱ  Pause" if on else "▶  Play")

    def toggle(self):
        if self.ready:
            self.set_playing(not self.playing)
        elif self.source and not self.loading:
            self.started_at = time.monotonic()
            self.progress = 0
            self.samples = 0
            self.loading = True
            self.quick.set_visible(bool(self.espeak and self.engine == "Kokoro"))
            self.play.set_label("Preparing…")
            self.update_tools()
            self.status.set_text("Preparing · " + self.engine)
            threading.Thread(target=self.generate, daemon=True).start()

    def seek(self, t):
        if not self.ready:
            return
        self.pos = max(0, min(t, self.duration - 0.001))
        self.audio.seek(
            self.rate,
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
            Gst.SeekType.SET,
            int(self.pos * Gst.SECOND),
            Gst.SeekType.NONE,
            -1,
        )

    def jump(self, d):
        if self.ready:
            self.seek(self.cues[max(0, min(len(self.cues) - 1, self.active + d))][0])

    def speed(self, rate):
        self.rate = rate
        for n, b in self.buttons.items():
            style = b.get_style_context()
            (style.add_class if n == rate else style.remove_class)("chosen")
        self.seek(self.pos)

    def tick(self):
        if self.closed:
            return False
        if self.loading:
            self.time.set_text(
                f"Preparing   {self.progress}%   ·   {clock(time.monotonic() - self.started_at)} elapsed"
            )
            self.left.set_text(
                clock(self.samples / 24000) + " audio ready"
                if self.samples
                else "Waiting for " + self.engine
            )
        if self.ready:
            ok, pos = self.audio.query_position(Gst.Format.TIME)
            if ok:
                self.pos = pos / Gst.SECOND
            i = max(0, bisect.bisect_right([x[0] for x in self.cues], self.pos) - 1)
            if i != self.active:
                if self.active >= 0:
                    self.rows[self.active].get_style_context().remove_class("current")
                self.active = i
                self.rows[i].get_style_context().add_class("current")
                self.center()
            self.time.set_text(clock(self.pos) + "  /  " + clock(self.duration))
            self.left.set_text(
                clock(math.ceil((self.duration - self.pos) / self.rate))
                + f" left at {self.rate:g}×"
            )
            self.wave.queue_draw()
        return True

    def key(self, _, e):
        key = Gdk.keyval_name(e.keyval)
        if key == "Escape":
            self.win.destroy()
        elif key in ("p", "P"):
            self.compare_pauses()
        elif key == "space":
            self.toggle()
        elif key in ("Left", "Right"):
            self.seek(self.pos + (10 if key == "Right" else -10))
        elif key in ("minus", "plus", "equal", "KP_Add", "KP_Subtract"):
            step = -1 if key in ("minus", "KP_Subtract") else 1
            if e.state & Gdk.ModifierType.CONTROL_MASK:
                self.zoom(4 * step)
            else:
                self.speed(
                    SPEEDS[
                        max(
                            0,
                            min(
                                len(SPEEDS) - 1,
                                min(
                                    range(len(SPEEDS)),
                                    key=lambda i: abs(SPEEDS[i] - self.rate),
                                )
                                + step,
                            ),
                        )
                    ]
                )
        elif key in ("f", "F"):
            self.resume()
        elif key in ("Page_Up", "Page_Down", "Up", "Down"):
            self.manual()
            a = self.scroll.get_vadjustment()
            a.set_value(
                a.get_value()
                + (
                    a.get_page_size() * 0.8
                    if key.startswith("Page")
                    else self.font * 1.4
                )
                * (-1 if key.endswith("Up") else 1)
            )
        else:
            return False
        return True

    def close(self, *_):
        self.closed = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.audio.set_state(Gst.State.NULL)
        Gtk.main_quit()
        CONFIG.mkdir(parents=True, exist_ok=True)
        (CONFIG / "reader.json").write_text(
            json.dumps({"font": self.font, "rate": self.rate})
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--include-code", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--summary", type=Path)
    parser.add_argument(
        "--paused",
        action="store_true",
        help="Open a saved summary without starting playback",
    )
    parser.add_argument("--speed", type=float)
    args = parser.parse_args()
    if args.stop:
        stop_readers()
        return
    path = CONFIG / "reader-host"
    os.environ.setdefault(
        "LINUXUTILS_KOKORO_SSH_HOST", path.read_text().strip() if path.exists() else ""
    )
    if not Gtk.init_check()[0]:
        raise SystemExit("Display unavailable. Open the reader in your desktop session.")
    Gst.init(None)
    with (
        tempfile.TemporaryDirectory(
            prefix="antshiv-reader-", dir=GLib.get_user_runtime_dir()
        ) as tmp,
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as control,
    ):
        control.bind(str(Path(tmp) / "control"))
        if args.summary:
            wav = args.summary
            text = wav.with_suffix(".txt").read_text().strip()
            records = checked_cues(text, wav.with_suffix(".ndjson"), wav)
            app = Player(text, Path(tmp), os.getenv("LINUXUTILS_KOKORO_SSH_HOST", ""))
            if args.speed and 0.5 <= args.speed <= 3:
                app.speed(args.speed)
            app.parts = [text]
            app.cached = True
            app.load(
                wav,
                [(r["start"], text[r["from"] : r["to"]]) for r in records],
                not args.paused,
            )
        elif args.demo:
            base = Path(__file__).resolve().parents[1] / "docs/voice-overlay"
            plan = json.loads((base / "kokoro-bench/plan.json").read_text())
            app = Player(
                plan["source_text"],
                Path(tmp),
                os.getenv("LINUXUTILS_KOKORO_SSH_HOST", ""),
            )
            app.cached = True
            app.load(
                base / "kokoro-1x.wav",
                list(
                    zip(
                        [0, 1.5, 3.5, 5.925, 8.425, 10.5, 12.7, 14.6],
                        [x["source_text"] for x in plan["chunks"]],
                    )
                ),
                False,
            )
        else:
            host = os.environ["LINUXUTILS_KOKORO_SSH_HOST"]
            source = (
                read_file(args.file, args.include_code)
                if args.file
                else selected_text(
                    Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY).wait_for_text() or ""
                )
            )
            app = Player(source.strip(), Path(tmp), host)

        def stop(sock, condition):
            if control.recv(16) == b"stop":
                app.win.destroy()
                return False
            return True

        GLib.io_add_watch(control.fileno(), GLib.PRIORITY_HIGH, GLib.IO_IN, stop)
        Gtk.main()


if __name__ == "__main__":
    main()
