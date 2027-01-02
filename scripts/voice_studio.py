"""Voice Studio · local dictation, annotated tasks and two-track meeting notes."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

import voice_history
import voice_session as session
from voice_canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
MODES = {
    "dictate": ("Dictation", "Speak or type. Completed recordings appear in Start+B."),
    "meeting": ("Meeting notes", "Get consent first. Each source is saved separately on this device."),
    "annotate": ("Annotate", "Draw while speaking. Only the flattened PNG goes into the request."),
    "transform": ("Transform", "Apply a local template or vocabulary rule. Undo with Ctrl+Z."),
}
STYLE = voice_history.CSS + b"""
#hero { font-size: 26px; font-weight: bold; }
#brand { color: #66e6d4; font-weight: bold; letter-spacing: 2px; }
#panel, #panel box { background: #162438; border-radius: 14px; }
textview, textview text, entry { background: #1a2b40; color: #edf6ff; caret-color: #68e7da; }
textview { font-size: 16px; }
textview text selection { background: #346987; }
button#nav { background: transparent; color: #b6cce2; }
button#nav:hover { background: #253953; }
button#current { background: #22505c; color: #91fff0; }
button#stop { background: #ff806e; color: #211020; }
button { padding: 8px 12px; }
"""


def box(vertical=False, gap=10):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                   spacing=gap)


def label(text, name="hint"):
    return Gtk.Label(label=text, name=name, xalign=0)


def button(text, action, name="action"):
    item = Gtk.Button(label=text, name=name)
    item.connect("clicked", lambda *_: action())
    return item


def choose(values):
    combo = Gtk.ComboBoxText()
    for value in values:
        combo.append_text(value)
    combo.set_active(0)
    return combo


def scroll(widget):
    area = Gtk.ScrolledWindow()
    area.add(widget)
    return area


def editor():
    return Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=16, right_margin=16,
                        top_margin=14, bottom_margin=14, pixels_below_lines=4)


def contents(view):
    buf = view.get_buffer()
    return buf.get_text(*buf.get_bounds(), True)


def utilities(*args):
    sp.Popen([ROOT/"linuxutilities", *args])


class Studio(Gtk.Window):
    def __init__(self, mode="dictate", note=None):
        super().__init__(title="Linux Utilities · Voice Studio")
        self.set_default_size(1080, 700)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_border_width(18)
        self.note = note
        self.session = self.previous = self.last_export = None
        self.busy = False
        self.ocr = ""
        self.audio_events = []
        self.mode = mode
        self.connect("delete-event", self.closing)
        self.connect("key-press-event", self.key)
        root = box(gap=20)
        self.add(root)
        rail = box(True, 7)
        rail.set_name("panel")
        rail.set_border_width(12)
        root.add(rail)
        rail.add(label("LINUX UTILITIES", "brand"))
        rail.add(label("Voice Studio", "heading"))
        rail.add(Gtk.Separator())
        self.nav = {}
        for key, (title, _) in MODES.items():
            item = button(title, lambda k=key: self.switch(k))
            item.get_child().set_xalign(0)
            self.nav[key] = item
            rail.add(item)
        rail.add(Gtk.Separator())
        rail.add(button("History   ·   Start+B", self.history))
        rail.add(button("Recovery", self.recover))
        rail.add(button("Review correction", self.correction))
        rail.add(button("Sounds like", self.vocabulary))
        if (ROOT/"linuxutilities").exists():
            rail.add(button("AI Lab", lambda: utilities("lab")))
            rail.add(button("AI Engines", lambda: utilities("engines")))
            rail.add(button("Break settings", lambda: utilities("breaks", "settings")))
        rail.pack_end(label("LOCAL   /   CKE", "meta"), False, False, 4)
        main = box(True, 12)
        root.pack_start(main, True, True, 0)
        header = box()
        self.title_label = label("", "hero")
        header.pack_start(self.title_label, True, True, 0)
        self.clock = label("", "number")
        header.add(self.clock)
        self.record = button("●  Record", self.toggle, "copy")
        header.add(self.record)
        main.add(header)
        self.subtitle = label("")
        main.add(self.subtitle)
        self.sources = box()
        main.add(self.sources)
        self.sources.add(label("INPUT", "meta"))
        self.mic = Gtk.ComboBoxText()
        self.mic.append("@DEFAULT_SOURCE@", "Default microphone")
        try:
            for line in sp.check_output(["pactl", "list", "short", "sources"], text=True, timeout=2).splitlines():
                name = line.split()[1]
                if not name.endswith(".monitor"):
                    self.mic.append(name, name.replace("alsa_input.", "")[:38])
        except (OSError, sp.SubprocessError, IndexError):
            pass
        self.mic.set_active(0)
        self.sources.add(self.mic)
        self.model = Gtk.ComboBoxText()
        base_ready = (session.CKE/".venv/bin/python").is_file() and all(
            (session.RUN/name/"libmodel.so").is_file() for name in ("encoder", "decoder"))
        if base_ready:
            self.model.append("base", "Whisper Base · Live draft")
        import voice_native
        for ident, title, mode_hint in voice_native.selection():
            self.model.append(ident, title + " · " + mode_hint)
        if not self.model.get_model():
            self.model.append("base", "Choose a model in AI Engines")
        self.model.set_active(0)
        self.sources.add(self.model)
        self.system = Gtk.CheckButton(label="Include computer audio")
        self.sources.add(self.system)
        self.tools = box(gap=6)
        main.add(self.tools)
        self.canvas = Canvas(self.invalidate)
        self.tools.add(button("Select region", self.capture))
        self.tools.add(button("Open PNG", self.open_file))
        tool = choose(["Arrow", "Box", "Pen", "Redact"])
        tool.connect("changed", lambda c: setattr(self.canvas, "tool", c.get_active_text()))
        self.tools.add(tool)
        self.tools.add(button("Undo mark", self.canvas.undo))
        self.tools.add(button("Read text", self.read_image))
        self.tools.add(button("Clear image", self.clear_image))
        main.pack_start(self.canvas, True, True, 0)
        self.templates = box()
        main.add(self.templates)
        self.profile = choose(session.PROFILES)
        self.templates.add(self.profile)
        self.templates.add(button("Apply", self.transform))
        self.templates.add(button("Undo changes", self.undo))
        self.preview = label("", "meta")
        self.preview.set_ellipsize(Pango.EllipsizeMode.END)
        main.add(self.preview)
        self.view = editor()
        self.view.get_buffer().connect("changed", self.count)
        area = scroll(self.view)
        area.set_size_request(320, 110)
        main.pack_start(area, True, True, 0)
        actions = box(gap=6)
        main.add(actions)
        self.words = label("0 words")
        actions.pack_start(self.words, True, True, 0)
        actions.add(button("Read aloud", self.speak))
        actions.add(button("Save copy", self.save))
        actions.add(button("Copy text", lambda: self.copy(contents(self.view))))
        self.open_folder = button("Folder", lambda: sp.Popen(["xdg-open", self.last_export]))
        self.open_folder.set_sensitive(False)
        actions.add(self.open_folder)
        actions.add(button("Review request  →", self.review, "copy"))
        self.status = label("Ready   ·   Ctrl+R to record   ·   Ctrl+Enter to review")
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        main.add(self.status)
        if note:
            self.view.get_buffer().set_text(note.read_text())
            self.view.get_buffer().set_modified(False)
            self.status.set_text("Ctrl+E to review speech   ·   Ctrl+Shift+A to annotate   ·   Ctrl+S to save a copy")
        self.show_all()
        self.switch(mode)
        GLib.timeout_add(250, self.tick)

    def switch(self, mode):
        if self.busy or (self.session and "meeting" in (mode, self.mode)):
            self.status.set_text("Finish the current task first.")
            return
        self.mode = mode
        for k, item in self.nav.items():
            item.set_name("current" if mode == k else "nav")
        title, sub = MODES[mode]
        self.title_label.set_text(title)
        self.subtitle.set_text(sub)
        self.system.set_visible(mode == "meeting")
        self.tools.set_visible(mode == "annotate")
        self.canvas.set_visible(mode == "annotate")
        self.templates.set_visible(mode == "transform")
        self.preview.set_visible(bool(self.session))
        self.view.grab_focus()

    def count(self, *_):
        self.words.set_text(f"{len(contents(self.view).split())} words")

    def change(self, text):
        self.previous = contents(self.view)
        self.view.get_buffer().set_text(text)

    def undo(self):
        if self.previous is not None:
            self.change(self.previous)

    def transform(self):
        if contents(self.view).strip():
            self.change(session.transform(contents(self.view), self.profile.get_active_text()))

    def key(self, _, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if event.state & Gdk.ModifierType.SHIFT_MASK and event.keyval in (Gdk.KEY_A, Gdk.KEY_a):
                self.switch("annotate")
                return True
            actions = {Gdk.KEY_r: self.toggle, Gdk.KEY_Return: self.review,
                       Gdk.KEY_e: self.correction,
                       Gdk.KEY_z: self.undo, Gdk.KEY_s: self.save}
            if event.keyval in actions:
                actions[event.keyval]()
                return True
        return False

    def closing(self, *_):
        if self.busy or self.session:
            self.status.set_text("Stop recording and wait for processing before closing.")
            return True
        if ((self.view.get_buffer().get_modified() and contents(self.view).strip())
                or (self.canvas.shapes and not self.last_export)):
            dialog = Gtk.MessageDialog(transient_for=self, text="Discard unsaved edits?",
                                       buttons=Gtk.ButtonsType.NONE)
            dialog.add_button("Keep editing", 0)
            dialog.add_button("Discard", 1)
            result = dialog.run()
            dialog.destroy()
            return result != 1
        return False

    def history(self):
        sp.Popen([sys.executable, Path(__file__).with_name("voice_history.py")])

    def copy(self, text):
        if not text.strip():
            self.status.set_text("Nothing to copy yet.")
            return
        try:
            voice_history.copy_text(text)
            self.status.set_text("Copied to clipboard.")
        except (OSError, sp.SubprocessError):
            self.status.set_text("Clipboard unavailable. Select and copy the text manually.")

    def save(self):
        text = contents(self.view)
        if text.strip():
            try:
                session.save_note(session.folder(session.NOTES, "edit-"), text)
                self.view.get_buffer().set_modified(False)
                self.status.set_text("New version saved to Start+B. Original preserved.")
            except OSError:
                self.status.set_text("Save failed. Check disk space and permissions.")

    def job(self, message, work, done):
        if self.busy:
            return
        self.busy = True
        self.record.set_sensitive(False)
        self.status.set_text(message)

        def finish(value, error):
            self.busy = False
            self.record.set_sensitive(True)
            self.sources.set_sensitive(not self.session)
            self.show()
            if error:
                self.status.set_text(str(error) if isinstance(error, ValueError) else
                                     message + " failed. Check local tools, permissions and disk space.")
            else:
                done(value)
            return False

        def run():
            try:
                GLib.idle_add(finish, work(), None)
            except Exception as error:
                GLib.idle_add(finish, None, error)

        threading.Thread(target=run, daemon=True).start()

    def model_name(self):
        ident = self.model.get_active_id() or ""
        return ident.removeprefix("native:") if ident.startswith("native:") else ""

    def toggle(self):
        if self.busy:
            return
        if self.session:
            recording, self.session = self.session, None
            self.audio_events.append(dict(type="dictation", start_ns=int(self.started*1e9),
                                          end_ns=time.monotonic_ns(), model=recording.model or "whisper-base"))
            self.record.set_label("●  Record")
            self.record.set_name("copy")
            self.clock.set_text("")
            self.preview.hide()
            self.job("Transcribing · audio saved under VoiceNotes", recording.finish,
                     lambda result: self.append(result, recording.path))
            return
        try:
            source = None
            if self.mode == "meeting" and self.system.get_active():
                sink = sp.check_output(["pactl", "get-default-sink"], timeout=2, text=True).strip()
                source = sink + ".monitor"
            self.session = session.Session(Path(GLib.get_user_runtime_dir()), self.mic.get_active_id(),
                                           source, self.model_name())
        except BlockingIOError:
            self.status.set_text("Another dictation is active. Finish it first.")
            return
        except (OSError, sp.SubprocessError, ValueError, RuntimeError):
            self.status.set_text("Could not start. Check parec, microphone and local model.")
            return
        self.sources.set_sensitive(False)
        self.started = time.monotonic()
        self.record.set_label("■  Stop")
        self.record.set_name("stop")
        self.preview.set_text("Listening…" if self.session.live else "Batch · transcription starts on stop")
        self.preview.show()
        self.status.set_text("Recording microphone" + (" + computer audio" if source else "") +
                             f"   ·   {self.session.limit}s limit   ·   Ctrl+R to stop")

    def tick(self):
        if self.session:
            elapsed = int(time.monotonic()-self.started)
            self.clock.set_text("%02d:%02d" % divmod(elapsed, 60))
            if elapsed >= self.session.limit:
                self.toggle()
            elif any(t.proc.poll() is not None or t.error for t in self.session.tracks):
                self.toggle()
                self.status.set_text("Audio input interrupted. Checking saved audio…")
            elif self.session.live:
                self.preview.set_text(self.session.live.line())
        return True

    def append(self, result, path=None):
        text, failed = result
        existing = contents(self.view)
        self.note = path/"transcript.txt" if path and not existing else None
        self.change(existing + ("\n\n" if existing else "") + text)
        if not existing:
            self.view.get_buffer().set_modified(False)
        self.status.set_text("Saved in Start+B" + (" · Retry in Recovery — " + ", ".join(failed)
                                                   if failed else " · Review and edit below"))

    def recover(self):
        if self.session or self.busy:
            return
        paths = sorted((p.parent for p in session.NOTES.glob("studio-*/.pending")
                        if not p.parent.is_symlink() and (p.parent/"recording.wav").is_file()),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        if not paths:
            self.status.set_text("No interrupted Studio recordings.")
            return
        dialog = Gtk.Dialog(title="Retry transcription", transient_for=self)
        combo = choose([time.strftime("%d %b %Y  %H:%M:%S", time.localtime(p.stat().st_mtime))
                        + "   " + p.name for p in paths])
        dialog.get_content_area().add(combo)
        dialog.add_button("Cancel", 0)
        dialog.add_button("Retry", 1)
        dialog.show_all()
        retry = dialog.run()
        path = paths[combo.get_active()]
        dialog.destroy()
        if retry == 1:
            model = self.model_name()
            runtime = Path(GLib.get_user_runtime_dir())
            self.job("Recovering audio", lambda: session.recover(runtime, path, model),
                     lambda result: self.append(result, path))

    def speak(self):
        text = contents(self.view)
        if self.session or self.busy or not text.strip():
            return
        def read():
            from voice_speech import speak
            speak(None, 8111, text, None)
        self.job("Reading via local Kokoro", read, lambda _: self.status.set_text("Playback complete."))

    def invalidate(self):
        self.ocr = ""
        self.last_export = None
        self.open_folder.set_sensitive(False)

    def clear_image(self):
        self.canvas.image = self.canvas.drag = None
        self.canvas.shapes.clear()
        self.canvas.marks.clear()
        self.canvas.refresh()

    def load(self, data):
        try:
            if data:
                self.canvas.load(data)
            self.status.set_text("Image loaded." if data else "Selection cancelled.")
        except GLib.Error:
            self.status.set_text("Could not open PNG.")

    def open_file(self):
        dialog = Gtk.FileChooserDialog(title="Open screenshot", transient_for=self)
        dialog.add_button("Cancel", 0)
        dialog.add_button("Open", 1)
        filt = Gtk.FileFilter()
        filt.add_mime_type("image/png")
        dialog.add_filter(filt)
        if dialog.run() == 1:
            try:
                self.load(Path(dialog.get_filename()).read_bytes())
            except OSError:
                self.status.set_text("Unable to read screenshot.")
        dialog.destroy()

    def capture(self):
        if self.busy or self.session:
            self.status.set_text("Select the region before starting a recording.")
            return
        def grab():
            time.sleep(.3)
            return sp.run(["flameshot", "gui", "--raw"], stdout=sp.PIPE, timeout=120).stdout
        self.hide()
        self.job("Selecting region with Flameshot", grab, self.load)

    def read_image(self):
        if self.busy or self.session or not self.canvas.image:
            self.status.set_text("Finish recording and load an image before OCR.")
            return
        data = self.canvas.png()
        def read():
            if shutil.which("tesseract"):
                return sp.check_output(["tesseract", "stdin", "stdout"], input=data, timeout=60).decode()
            import tempfile
            import screen_ocr
            screen_ocr.CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"input.png"
                path.write_bytes(data)
                return screen_ocr.recognize(path)[0]
        def done(result):
            if self.canvas.image and not self.canvas.drag and self.canvas.png() == data:
                self.ocr = result.strip()
                self.status.set_text(f"OCR · {len(self.ocr)} characters. Check Review request.")
        self.job("Reading flattened image", read, done)

    def review(self):
        if self.busy or self.session:
            self.status.set_text("Finish recording before reviewing.")
            return
        image = self.mode == "annotate"
        try:
            png = self.canvas.png() if image else None
            text = contents(self.view)
            preview = session.request(text, "annotated.png" if png else None, self.ocr)
        except ValueError as error:
            self.status.set_text(str(error))
            return
        dialog = Gtk.Dialog(title="Review agent request", transient_for=self, modal=True)
        dialog.set_default_size(680, 460)
        area = dialog.get_content_area()
        area.set_border_width(16)
        area.set_spacing(12)
        area.add(label("Local export only   ·   Nothing is sent to an agent", "meta"))
        view = editor()
        view.set_editable(False)
        view.get_buffer().set_text(preview)
        area.pack_start(scroll(view), True, True, 0)
        dialog.add_button("Back to edit", 0)
        dialog.add_button("Export & copy", 1)
        dialog.show_all()
        result = dialog.run()
        dialog.destroy()
        if result == 1:
            try:
                timeline = []
                if png:
                    timeline = [dict(type="image", start_ns=self.canvas.loaded_ns),
                                *self.canvas.marks, *self.audio_events]
                    timeline.sort(key=lambda event: event["start_ns"])
                self.last_export, prompt = session.export(text, png, self.ocr, timeline)
                self.open_folder.set_sensitive(True)
                self.copy(prompt)
                self.status.set_text(self.status.get_text() + "   ·   " + str(self.last_export))
                self.view.get_buffer().set_modified(False)
            except OSError:
                self.status.set_text("Export failed. Check disk space and permissions.")

    def correction(self):
        import ai_lab_data as lab
        if self.session or self.busy:
            self.status.set_text("Finish recording before reviewing corrections.")
            return
        try:
            review = lab.speech_review(self.note)
        except (OSError, ValueError) as error:
            self.status.set_text(str(error))
            return
        original, _, frames = review
        dialog = Gtk.Dialog(title="Review speech correction", transient_for=self, modal=True)
        dialog.set_default_size(800, 490)
        area = dialog.get_content_area()
        area.set_border_width(18)
        area.set_spacing(12)
        area.add(label("Review speech correction", "hero"))
        area.add(label("Check every spoken word. Leave out summaries, extra instructions and edits for style."))
        columns = box()
        area.pack_start(columns, True, True, 0)
        corrected = editor()
        for title, view, text in (("ORIGINAL ASR", editor(), original),
                                  ("CHECKED TRANSCRIPT", corrected, contents(self.view))):
            column = box(True)
            columns.pack_start(column, True, True, 0)
            column.add(label(title, "meta"))
            view.set_editable(view is corrected)
            view.get_buffer().set_text(text)
            column.pack_start(scroll(view), True, True, 0)
        actions = box()
        area.add(actions)
        status = label("Saving a local example leaves the speech model unchanged.")
        status.set_line_wrap(True)
        status.set_max_width_chars(80)
        player = None

        def play():
            nonlocal player
            if player and player.poll() is None:
                player.terminate()
                return
            try:
                player = sp.Popen(["pw-play", self.note.with_name("recording.wav")])
            except OSError:
                status.set_text("Replay requires pw-play.")

        actions.add(button(f"Replay / stop   {frames/16000:.1f}s", play))
        combo = Gtk.ComboBoxText()
        actions.pack_start(combo, True, True, 0)
        pairs = []

        def add_rule():
            if combo.get_active() < 0:
                return
            try:
                lab.change_term(*pairs[combo.get_active()])
                status.set_text("Word rule active for technical dictation. No audio copied.")
            except (OSError, ValueError) as error:
                status.set_text(str(error))

        rule = button("Add to Sounds like", add_rule)
        actions.add(rule)

        def refresh(*_):
            pairs[:] = lab.corrections(original, contents(corrected))
            combo.remove_all()
            for heard, wanted in pairs:
                combo.append_text(f"{heard[:22]}  →  {wanted[:22]}")
            if not pairs:
                combo.append_text("No short substitutions")
            combo.set_active(0)
            rule.set_sensitive(bool(pairs))

        corrected.get_buffer().connect("changed", refresh)
        refresh()
        consent = Gtk.CheckButton(label="I checked the transcript and approve a private copy of this audio and text in AI Lab.")
        area.add(consent)
        area.add(status)
        dialog.add_button("Close", 0)
        dialog.add_button("Apply text only", 1)
        save = dialog.add_button("Save example", 2)
        save.set_sensitive(False)
        consent.connect("toggled", lambda c: save.set_sensitive(c.get_active()))
        corrected.get_buffer().connect("changed", lambda *_: consent.set_active(False))
        dialog.show_all()
        try:
            while True:
                result = dialog.run()
                if result not in (1, 2):
                    break
                text = contents(corrected)
                if result == 2:
                    if not consent.get_active():
                        continue
                    try:
                        lab.approve_speech(self.note, text, review)
                    except (OSError, ValueError) as error:
                        status.set_text(str(error))
                        continue
                    self.status.set_text("Example saved locally. Manage it in AI Lab → Library. ASR weights unchanged.")
                else:
                    self.status.set_text("Applied to editor only. Save a copy to keep this revision.")
                self.change(text)
                break
        finally:
            if player and player.poll() is None:
                player.terminate()
            dialog.destroy()

    def vocabulary(self):
        import ai_lab_data as lab
        dialog = Gtk.Dialog(title="Sounds like · Personal vocabulary", transient_for=self)
        dialog.set_default_size(570, 470)
        area = dialog.get_content_area()
        area.set_border_width(16)
        area.set_spacing(10)
        area.add(label("Sounds like", "hero"))
        area.add(label("Enter the words ASR typed. Use a specific phrase to avoid unwanted changes."))
        heard = Gtk.Entry(placeholder_text="sea kernel engine", max_length=96)
        wanted = Gtk.Entry(placeholder_text="C-Kernel-Engine", max_length=96)
        inputs = box()
        area.add(inputs)
        for title, field in (("Sounds like", heard), ("Write as", wanted)):
            column = box(True, 5)
            column.add(label(title, "meta"))
            column.add(field)
            inputs.pack_start(column, True, True, 0)
        rules = Gtk.ComboBoxText()
        area.add(label("Active word rules   ·   select to inspect or remove", "meta"))
        area.add(rules)
        active = []
        def inspect(combo):
            if combo.get_active() >= 0:
                source, target = active[combo.get_active()]
                heard.set_text(source)
                wanted.set_text(target)
        rules.connect("changed", inspect)
        suggestions = Gtk.ComboBoxText()
        area.add(label("Repeated corrections   ·   review before adding", "meta"))
        area.add(suggestions)
        options = []
        def fill(combo):
            if options and combo.get_active() >= 0:
                _, source, target = options[combo.get_active()]
                heard.set_text(source)
                wanted.set_text(target)
        suggestions.connect("changed", fill)
        status = label("Applies to technical dictation. Model weights stay unchanged.")
        area.add(status)
        def update(action=None):
            try:
                if action == 2:
                    if rules.get_active() < 0:
                        raise ValueError("Select an active rule to remove.")
                    lab.change_term(active[rules.get_active()][0])
                    status.set_text("Selected rule removed.")
                elif action == 1:
                    lab.change_term(heard.get_text(), wanted.get_text())
                    status.set_text("Word rule active for future technical dictation.")
                rules.remove_all()
                active[:] = sorted(lab.vocabulary().items())
                for source, target in active:
                    rules.append_text(f"{source[:32]}   →   {target[:32]}")
                rules.set_sensitive(bool(active))
                rules.set_tooltip_text(f"{len(active)} active rules")
                suggestions.remove_all()
                options[:] = lab.repeated_corrections()
                for count, source, target in options:
                    suggestions.append_text(f"{count} clips   ·   {source} → {target}")
                suggestions.set_sensitive(bool(options))
                if not options:
                    suggestions.append_text("No repeated substitutions yet")
                    suggestions.set_active(0)
                if options:
                    status.set_text(f"{len(options)} suggestions from approved recordings. Choose one to review.")
            except (ValueError, OSError) as e:
                status.set_text(str(e))
        update()
        dialog.add_button("Close", 0)
        dialog.add_button("Remove selected", 2)
        dialog.add_button("Add rule", 1)
        dialog.show_all()
        while (action := dialog.run()) in (1, 2):
            update(action)
        dialog.destroy()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES, default="dictate", nargs="?")
    parser.add_argument("--note", type=Path)
    args = parser.parse_args()
    if args.note and (args.note.parent.parent != session.NOTES or args.note.parent.is_symlink()
                      or args.note.name != "transcript.txt" or args.note.is_symlink() or not args.note.is_file()):
        parser.error("Choose a local transcript from history")
    provider = Gtk.CssProvider()
    provider.load_from_data(STYLE)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, 800)
    window = Studio(args.mode, args.note)
    window.connect("destroy", Gtk.main_quit)
    Gtk.main()


if __name__ == "__main__":
    main()
