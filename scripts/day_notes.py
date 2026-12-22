#!/usr/bin/python3
"""Local, date-indexed drafts for the LinuxUtilities calendar."""
import datetime as dt
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import uuid

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk

HERE = Path(__file__).resolve().parent
NOTES = Path(GLib.get_user_data_dir()) / "linuxutilities" / "notes"


def write_note(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def recorder(folder, stem):
    args = [sys.executable, str(HERE / "voice_note.py"), "--overlay-record",
            "--overlay-model", "b", "--allow-default-mic", "--verbatim", "--max-seconds",
            "900", "--out-dir", str(folder), "--name", stem]
    kit = Path(os.getenv("VOICE_HOME", "~/.local/share/linuxutilities/voice")).expanduser()
    if (kit / "ready").is_file():
        args.extend(["--cke", str(kit / "cke"), "--run-dir", str(kit / "run")])
    return sp.Popen(args, stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


CSS = b"""
window, #pad, popover, calendar, menu { background: #0d1b2a; color: #edf7ff; }
#pad { padding: 16px; }
#eyebrow { color: #89f1d0; letter-spacing: 3px; font-size: 12px; font-weight: bold; }
#heading { font-size: 25px; font-weight: bold; }
button { background: #1b3043; color: #edf7ff; border: 1px solid #395269; border-radius: 10px;
 padding: 7px 11px; font-size: 15px; font-weight: 600; text-shadow: none; box-shadow: none; }
button:hover, button:checked, menuitem:hover { background: #25516a; }
button:disabled { color: #90a5ba; }
#record, #draft, calendar:selected { background: #91f2ce; color: #082431; border-color: #91f2ce; }
#record:hover, #draft:hover { background: #c4ffe9; }
#sheet { border: 1px solid #324f66; border-radius: 14px; padding: 7px; background: #182c40; }
textview, textview text { background: #182c40; color: #f3f9ff; caret-color: #86ffdb; font: 18px Sans; }
textview text selection { background: #38688c; }
#status, #count { color: #b9d7e2; font-size: 14px; }
calendar { font-size: 16px; padding: 6px; }
"""


def skyline(widget, cr):
    cr.translate(widget.get_allocated_width(), widget.get_allocated_height())
    cr.set_source_rgb(.69, 1, .94)
    cr.arc(-24, -45, 10, 0, 6.29)
    cr.fill()
    cr.set_source_rgb(.051, .106, .165)
    cr.arc(-28, -48, 10, 0, 6.29)
    cr.fill()
    for x, y in [(153, 41), (112, 55), (77, 42), (48, 30), (124, 29), (68, 57)]:
        cr.set_source_rgb(.6, .94, .93)
        cr.arc(-x, -y, 1.1, 0, 6.29)
        cr.fill()
    for ridge, color in [
        ([(190,1),(137,20),(121,15),(93,35),(56,14),(33,22),(0,7)], (.32,.85,.84)),
        ([(162,1),(117,10),(92,6),(61,17),(36,9),(0,16)], (.22,.53,.66))]:
        cr.move_to(-ridge[0][0], 0)
        for x,y in ridge:
            cr.line_to(-x,-y)
        cr.line_to(0,0)
        cr.set_source_rgb(.08,.17,.24)
        cr.fill_preserve()
        cr.set_source_rgb(*color)
        cr.set_line_width(1.2)
        cr.stroke()


class Pad(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="LinuxUtilities Day Notes")
        self.set_role("linuxutilities-notes")
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_default_size(544, 644)
        self.set_position(Gtk.WindowPosition.MOUSE)
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), style, 700)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, name="pad")
        self.add(root)
        self.pending = 0
        self.loading = self.dirty = False
        self.path = self.proc = None
        self.mode = ""
        self.saved = ""
        self.head = Gtk.Label(name="heading", xalign=0)
        self.pin = Gtk.ToggleButton(label="Pin")
        self.pin.set_valign(Gtk.Align.CENTER)
        self.pin.set_tooltip_text("Stay above windows on every workspace")
        self.pin.connect("toggled", self.pinned)
        title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title.add(Gtk.Label(label="DAY NOTES", name="eyebrow", xalign=0))
        title.add(self.head)
        sky = Gtk.DrawingArea(width_request=174, height_request=62)
        sky.connect("draw", skyline)
        self.row(root, title, self.pin, sky)
        self.month = Gtk.MenuButton()
        self.dates = Gtk.Popover.new(self.month)
        self.month.set_popover(self.dates)
        dates_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
        self.dates.add(dates_box)
        self.calendar = Gtk.Calendar()
        self.calendar.connect("day-selected", self.select_date)
        self.calendar.connect("month-changed", self.mark_dates)
        dates_box.pack_start(self.calendar, False, False, 0)
        self.drafts = Gtk.ComboBoxText()
        self.drafts.connect("changed", self.choose)
        self.new = self.button("+ Draft", self.new_draft)
        self.today = self.button("Today", lambda *_: self.open_day(dt.date.today()))
        dates_box.add(self.today)
        dates_box.show_all()
        self.new.set_name("draft")
        self.row(root, self.drafts, self.month, self.new)
        self.count = Gtk.Label(name="count", xalign=0)
        self.editor = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=14,
                                   right_margin=14, top_margin=12, bottom_margin=12, pixels_below_lines=4)
        self.editor.get_accessible().set_name("Note text")
        self.buf = self.editor.get_buffer()
        self.title_tag = self.buf.create_tag("title", weight=700, scale=1.35, pixels_below_lines=12)
        self.buf.connect("changed", self.changed)
        scroll = Gtk.ScrolledWindow(min_content_height=120)
        scroll.set_name("sheet")
        scroll.add(self.editor)
        root.pack_start(scroll, True, True, 0)
        self.record = self.button("Dictate", self.dictate)
        self.record.set_name("record")
        self.record.set_tooltip_text("Record with the local Whisper model. Stop to insert text.")
        self.read = self.button("Read aloud", self.speak)
        self.read.set_tooltip_text("Read the selection or full note with offline eSpeak NG")
        files = self.button("Files", self.files)
        for button, icon in [(self.record,"audio-input-microphone-symbolic"),
                             (self.read,"audio-volume-high-symbolic"), (files,"folder-symbolic")]:
            button.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
            button.set_always_show_image(True)
        self.status = Gtk.Label(name="status", xalign=0, wrap=True, max_width_chars=45)
        self.row(root, self.count, self.status)
        root.add(Gtk.Separator())
        self.row(root, self.record, self.read, files)
        self.connect("delete-event", self.close_request)
        self.connect("key-press-event", self.keys)
        self.show_all()
        self.pin.set_active(True)

    @staticmethod
    def row(parent, first, *items):
        box = Gtk.Box(spacing=8)
        box.pack_start(first, True, True, 0)
        for item in items:
            box.pack_start(item, False, False, 0)
        parent.pack_start(box, False, False, 0)

    @staticmethod
    def button(label, action):
        button = Gtk.Button(label=label)
        button.connect("clicked", action)
        return button

    def pinned(self, button):
        active = button.get_active()
        self.set_keep_above(active)
        self.stick() if active else self.unstick()
        button.set_label("Unpin" if active else "Pin")

    def files(self, *_):
        NOTES.mkdir(parents=True, mode=0o700, exist_ok=True)
        Gio.AppInfo.launch_default_for_uri(NOTES.as_uri(), None)

    def keys(self, _, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if event.keyval == Gdk.KEY_s:
                self.flush()
                return True
            if event.keyval == Gdk.KEY_n and not self.proc:
                self.new_draft()
                return True
        return False

    def mark_dates(self, *_):
        year, month, _ = self.calendar.get_date()
        self.calendar.clear_marks()
        for file in NOTES.glob(f"{year:04}-{month+1:02}-??*.txt"):
            try:
                day = dt.date.fromisoformat(file.name[:10])
            except ValueError:
                continue
            self.calendar.mark_day(day.day)

    def select_date(self, *_):
        if not self.loading:
            y, m, d = self.calendar.get_date()
            if d:
                self.open_day(dt.date(y, m+1, d))

    def open_day(self, day):
        if self.proc or not self.flush():
            return
        self.loading = True
        self.day = day
        self.calendar.select_month(day.month-1, day.year)
        self.calendar.select_day(day.day)
        self.head.set_text(day.strftime("%A, %b %-d"))
        self.month.set_label(day.strftime("%b %Y") + "  ▾")
        self.dates.popdown()
        self.mark_dates()
        self.drafts.remove_all()
        self.drafts.append(str(day), "Daily note")
        for file in sorted(NOTES.glob(f"{day}-*.txt")):
            self.drafts.append(file.stem, "Draft " + file.stem[11:])
        self.drafts.set_active(0)
        self.loading = False
        self.choose()

    def new_draft(self, *_):
        if not self.flush():
            return
        name = dt.datetime.now().strftime("%H%M%S") + "-" + uuid.uuid4().hex[:4]
        key = f"{self.day}-{name}"
        self.drafts.append(key, "Draft " + name)
        self.drafts.set_active_id(key)

    def choose(self, *_):
        if self.loading or not self.flush():
            return
        path = NOTES / (self.drafts.get_active_id() + ".txt")
        try:
            text = path.read_text(encoding="utf8") if path.exists() else ""
        except (OSError, UnicodeError):
            self.status.set_text("Cannot read that draft. Current note retained.")
            return
        self.saved = text
        self.path = path
        self.loading = True
        self.buf.set_text(text)
        self.buf.place_cursor(self.buf.get_end_iter())
        self.loading = False
        self.status.set_text("✓  Saved locally" if path.exists() else "Type or dictate. Drafts save automatically.")
        self.editor.grab_focus()

    def changed(self, *_):
        start, end = self.buf.get_bounds()
        words = len(self.buf.get_text(start, end, True).split())
        self.count.set_text(f"{words} word" + ("" if words == 1 else "s"))
        self.buf.remove_tag(self.title_tag, start, end)
        first = start.copy()
        if not first.ends_line():
            first.forward_to_line_end()
            self.buf.apply_tag(self.title_tag, start, first)
        if self.loading:
            return
        if not self.proc:
            self.status.set_text("Saving…")
        self.dirty = True
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(350, self.save_later)

    def save_later(self):
        self.pending = 0
        self.flush()
        return False

    def flush(self):
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0
        if not self.dirty:
            return True
        text = self.buf.get_text(*self.buf.get_bounds(), True)
        try:
            current = self.path.read_text(encoding="utf8") if self.path.exists() else ""
            if current != self.saved:
                backup = NOTES / f"{self.day}-recovered-{uuid.uuid4().hex[:8]}.txt"
                write_note(backup, text)
                self.path = backup
                self.loading = True
                self.drafts.append(backup.stem, "Recovered " + backup.stem[-8:])
                self.drafts.set_active_id(backup.stem)
                self.loading = False
                self.status.set_text("File changed elsewhere. Saved your edits as a new draft.")
            else:
                write_note(self.path, text)
                if not self.proc:
                    self.status.set_text("✓  Saved locally")
        except (OSError, UnicodeError):
            self.status.set_text("Save failed. Check the folder and free space before closing.")
            return False
        self.saved = text
        self.dirty = False
        self.mark_dates()
        return True

    def busy(self, mode):
        self.mode = mode
        for widget in [self.calendar, self.drafts, self.new, self.today]:
            widget.set_sensitive(not mode)
        self.record.set_sensitive(mode in ("", "record"))
        self.record.set_label("Stop & insert" if mode == "record" else "Dictate")
        self.read.set_sensitive(mode in ("", "play"))
        self.read.set_label("Stop" if mode == "play" else "Read aloud")

    def dictate(self, *_):
        if self.mode == "record":
            try:
                self.proc.stdin.write(b"\n")
                self.proc.stdin.close()
            except OSError:
                pass
            self.busy("decode")
            self.status.set_text("Transcribing locally…")
            return
        if self.proc or not self.flush():
            return
        stem = "notepad_" + uuid.uuid4().hex[:10]
        folder = Path.home() / "VoiceNotes"
        try:
            self.proc = recorder(folder, stem)
        except OSError:
            self.status.set_text("Recorder unavailable.")
            return
        self.capture = folder / f"{stem}_{self.proc.pid}"
        self.mark = self.buf.create_mark(None, self.buf.get_iter_at_mark(self.buf.get_insert()), True)
        self.busy("record")
        self.status.set_text("Recording  ·  15 min limit  ·  Audio saved in ~/VoiceNotes")
        GLib.timeout_add(150, self.poll)

    def speak(self, *_):
        if self.mode == "play":
            self.proc.terminate()
            return
        if self.proc:
            return
        text = self.buf.get_text(*(self.buf.get_selection_bounds() or self.buf.get_bounds()), True)
        if not text.strip():
            self.status.set_text("Type or dictate a note first.")
            return
        self.tmp = tempfile.TemporaryDirectory(prefix="day-notes-")
        source = Path(self.tmp.name) / "speech.txt"
        source.write_text(text)
        self.wav = source.with_suffix(".wav")
        try:
            exe = shutil.which("espeak-ng") or str(Path.home()/".local/bin/espeak-ng")
            self.proc = sp.Popen([exe, "-v", "en-us", "-s", "158", "-f", str(source), "-w", str(self.wav)])
        except OSError:
            self.tmp.cleanup()
            self.status.set_text("Install eSpeak NG to read notes offline.")
            return
        self.busy("synthesize")
        self.status.set_text("Preparing offline speech…")
        GLib.timeout_add(100, self.poll)

    def poll(self):
        rc = self.proc.poll()
        if rc is None:
            return True
        self.proc = None
        if self.mode in ("record", "decode"):
            try:
                text = (self.capture / "transcript.txt").read_text().strip()
                if rc or not text:
                    raise ValueError()
                pos = self.buf.get_iter_at_mark(self.mark)
                previous = pos.copy()
                prefix = " " if previous.backward_char() and not previous.get_char().isspace() else ""
                suffix = " " if not pos.is_end() and not pos.get_char().isspace() else ""
                self.buf.insert(pos, prefix + text + suffix)
                self.editor.scroll_to_iter(pos, 0.1, False, 0, 0)
                self.flush()
            except (ValueError, OSError):
                self.status.set_text("No transcript. Check the microphone and ~/VoiceNotes.")
            finally:
                self.buf.delete_mark(self.mark)
        else:
            if self.mode == "synthesize" and rc == 0:
                try:
                    self.proc = sp.Popen(["pw-play", str(self.wav)])
                    self.busy("play")
                    self.status.set_text("Reading aloud  ·  Offline")
                    return True
                except OSError:
                    rc = 1
            self.tmp.cleanup()
            self.status.set_text("Playback stopped." if rc in (0,-15) else "Could not play speech.")
        self.busy("")
        self.editor.grab_focus()
        return False

    def close_request(self, *_):
        if self.mode == "record":
            self.dictate()
            return True
        if self.mode in ("play","synthesize"):
            self.proc.terminate()
            self.proc.wait()
            self.tmp.cleanup()
        elif self.proc:
            self.status.set_text("Wait for transcription before closing.")
            return True
        return not self.flush()


class DayNotes(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.antshiv.LinuxUtilities.DayNotes",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)

    def do_command_line(self, command):
        args = command.get_arguments()
        day = dt.date.fromisoformat(args[1]) if len(args)>1 else dt.date.today()
        win = self.get_active_window() or Pad(self)
        if not win.path or len(args)>1:
            win.open_day(day)
        win.present()
        return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(DayNotes().run(sys.argv))
