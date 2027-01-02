"""Browse local final transcripts without starting a recorder or a model."""
import os
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import base64
import json
import re
import sqlite3
from collections import Counter
import wave
from array import array


class Library:
    """The files remain authoritative. SQLite stores favorites and view preferences alongside the index."""

    def __init__(self, root, path=None):
        self.root = root
        if path:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.close(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600))
        self.db = sqlite3.connect(path or ":memory:", timeout=1)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS notes(
            folder TEXT PRIMARY KEY, stamp INTEGER, size INTEGER, body TEXT,
            folded TEXT, favorite INTEGER DEFAULT 0)""")

        self.db.execute("CREATE TABLE IF NOT EXISTS preferences(name TEXT PRIMARY KEY, value INTEGER)")

    def preference(self, name, default):
        row = self.db.execute("SELECT value FROM preferences WHERE name=?", (name,)).fetchone()
        return row[0] if row else default

    def save(self, name, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO preferences VALUES(?,?)", (name, value))

    def lengths(self, notes):
        result = {}
        for row in notes:
            path = self.audio(row["folder"])
            if path:
                try:
                    with wave.open(str(path), "rb") as wav:
                        result[row["folder"]] = wav.getnframes() / wav.getframerate()
                except (OSError, EOFError, wave.Error, ZeroDivisionError, ValueError):
                    pass
        return result

    def refresh(self):
        if not self.root.exists():
            return False
        folders = list(self.root.iterdir())
        with self.db:
            known = {key: (stamp, size) for key, stamp, size in
                     self.db.execute("SELECT folder,stamp,size FROM notes")}
            for folder in folders:
                path = folder / "transcript.txt"
                try:
                    if folder.is_symlink() or path.is_symlink() or not path.is_file():
                        continue
                    stat = path.stat()
                    signature = stat.st_mtime_ns, stat.st_size
                    if known.get(folder.name) != signature:
                        body = path.read_text(encoding="utf-8").rstrip("\r\n")
                        if not body.strip() or "\0" in body:
                            continue
                        self.db.execute("""INSERT INTO notes(folder,stamp,size,body,folded)
                            VALUES(?,?,?,?,?) ON CONFLICT(folder) DO UPDATE SET
                            stamp=excluded.stamp,size=excluded.size,
                            body=excluded.body,folded=excluded.folded""",
                            (folder.name, *signature, body, body.casefold()))
                    known.pop(folder.name, None)
                except (OSError, UnicodeError):
                    continue
            self.db.executemany("DELETE FROM notes WHERE folder=?", [(k,) for k in known])
        return True

    def find(self, query="", favorites=False, limit=-1):
        return self.db.execute("""SELECT folder, stamp, body, favorite FROM notes
            WHERE favorite >= ? AND (?='' OR instr(folded,?))
            ORDER BY stamp DESC,folder DESC LIMIT ?""",
            (int(favorites), query, query.casefold(), limit)).fetchall()

    def toggle(self, folder):
        with self.db:
            self.db.execute("UPDATE notes SET favorite=1-favorite WHERE folder=?", (folder,))

    def audio(self, folder):
        path = self.root / folder / "recording.wav"
        if (Path(folder).name == folder and folder not in ("", ".", "..")
                and not path.parent.is_symlink() and not path.is_symlink() and path.is_file()):
            return path


def library():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return Library(Path.home() / "VoiceNotes", data / "linuxutilities/voice-history/index.sqlite3")


def recent(root, limit=10):
    index = Library(root)
    try:
        if not index.refresh():
            return []
        return [(datetime.fromtimestamp(r["stamp"] / 1e9), r["body"]) for r in index.find(limit=limit)]
    finally:
        index.db.close()


def waveform(path):
    """Sample a bounded amount of PCM even for long recordings."""
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            seconds = round(frames / wav.getframerate())
            peaks = []
            if wav.getsampwidth() == 2:
                for i in range(96):
                    wav.setpos(i * frames // 96)
                    samples = array("h", wav.readframes(min(512, max(1, frames // 96))))
                    if sys.byteorder == "big":
                        samples.byteswap()
                    peaks.append(max(map(abs, samples), default=0))
            return peaks, f"{seconds // 60}:{seconds % 60:02d}"
    except (OSError, EOFError, wave.Error, ValueError, ZeroDivisionError):
        return [], ""


def clock(seconds):
    seconds = round(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def topics(text):
    skip = set("would could should going about there their these those think really like when then that what from this with have just something right more some very want".split())
    tokens = [w for w in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{3,}", text) if w.lower() not in skip]
    counts = Counter(w.casefold() for w in tokens)
    ranked = sorted(tokens, key=lambda w: -(counts[w.casefold()] + 3 * int("-" in w or w.isupper())
                                            + int(any(c.isupper() for c in w[1:]))))
    return list({w.casefold(): w for w in ranked}.values())[:5]


def panel_rows(index):
    """Private pipe to the GTK4 control center. Keep text out of process arguments."""
    if not index.refresh():
        return
    notes = index.find()
    lengths = index.lengths(notes)
    for note in notes:
        stamp = datetime.fromtimestamp(note["stamp"] / 1e9).strftime("%d %b %Y  ·  %H:%M")
        fields = [stamp, str(note["favorite"]), str(round(lengths.get(note["folder"], 0) * 1000)),
                  *(base64.b64encode(note[k].encode()).decode() for k in ("folder", "body"))]
        print("\t".join(fields))


def copy_text(text):
    command = (["wl-copy"] if os.getenv("WAYLAND_DISPLAY") and shutil.which("wl-copy")
               else ["xclip", "-selection", "clipboard", "-in"])
    subprocess.run(command, input=text.encode(), stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=5, start_new_session=True)


CSS = b"""
window { background: #101520; color: #edf2fc; }
label { color: inherit; }
#banner { background: linear-gradient(112deg,#153946,#17283f,#28243f); padding: 12px 16px;
          border: 1px solid #34465d; border-radius: 13px; }
#logo { background: linear-gradient(125deg,#165668,#463d80); border: 1px solid #5989a6;
        border-radius: 12px; padding: 8px 12px; color: #7ff7ec; font-size: 23px; }
#side { background: linear-gradient(150deg,#172838,#1b1c33); padding: 14px;
        border-radius: 14px; border: 1px solid #374963; }
#keywords { background: linear-gradient(115deg,#183443,#292745); border: 1px solid #3f526b;
            padding: 10px; border-radius: 10px; color: #cae7ff; }
#player { border: 1px solid #376077; }
#play,button:checked { background: linear-gradient(100deg,#197978,#50479c); }
#star { color: #ffc55a; font-size: 18px; }
scale trough { background: #475368; min-height: 5px; border-radius: 4px; }
scale highlight { background: linear-gradient(100deg,#51eee0,#9a7aff); }
#heading { font-size: 23px; font-weight: bold; }
#hint { color: #aebdd2; font-size: 14px; }
#meta { color: #86e2d8; font-weight: bold; font-size: 15px; }
#sheet, #sheet viewport, #sheet label { background: #191f2e; border-radius: 14px; }
#body { padding: 20px; }
#player { background: linear-gradient(105deg, #153538, #192843, #282543);
          border-radius: 12px; padding: 12px; }
treeview.view { background: #101520; color: #edf2fc; font-size: 16px; }
treeview.view:selected { background: linear-gradient(110deg,#155760,#403963); color: white; }
entry { background: #1a2334; color: white; border: 1px solid #344156; border-radius: 9px; }
button { border: none; border-radius: 8px; background: #243044; color: #eef5ff;
         box-shadow: none; text-shadow: none; padding: 8px 12px; font-weight: bold; }
button:hover { background: #365577; }
button#copy { background: linear-gradient(110deg,#70f4d8,#6fccfc); color: #09202d; }
button#copy:hover { background: #89f8e7; }
button:disabled { opacity: 0.5; }
"""


def show(app):
    from gi.repository import Gtk, Gdk, Pango, GLib
    old = app.get_active_window()
    if old:
        old.refresh()
        old.present()
        return
    try:
        index = library()
        temporary = False
    except (OSError, sqlite3.Error):
        index = Library(Path.home() / "VoiceNotes")
        temporary = True
    win = Gtk.ApplicationWindow(application=app, title="Transcript history")
    win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_default_size(1160, 680)
    win.set_border_width(18)

    def label(text, name):
        return Gtk.Label(label=text, xalign=0, name=name)

    def scroll(child):
        area = Gtk.ScrolledWindow()
        area.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        area.add(child)
        return area

    def column():
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

    root = column()
    win.add(root)
    header = Gtk.Box(spacing=10, name="banner")
    logo = Gtk.DrawingArea(name="logo")
    logo.set_size_request(50, 50)

    def draw_logo(widget, cr):
        cx, cy = widget.get_allocated_width()/2, widget.get_allocated_height()/2
        cr.set_line_cap(1)
        cr.set_line_width(3)
        for i, amplitude in enumerate((3, 7, 11, 6, 14, 8, 4)):
            cr.set_source_rgb(.32 + i*.07, .95 - i*.06, 1)
            cr.move_to(cx + (i-3)*5, cy-amplitude)
            cr.line_to(cx + (i-3)*5, cy+amplitude)
            cr.stroke()

    logo.connect("draw", draw_logo)
    header.add(logo)
    brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    brand.add(label("Voice History", "heading"))
    count = label("", "hint")
    brand.add(count)
    header.pack_start(brand, True, True, 0)
    def open_studio(mode, selected=False):
        args = [sys.executable, Path(__file__).with_name("voice_studio.py"), mode]
        if selected:
            if not current:
                return
            note = index.root / current["folder"] / "transcript.txt"
            if note.parent.is_symlink() or note.is_symlink() or not note.is_file():
                hint.set_text("Note unavailable. Refresh history.")
                return
            args.extend(["--note", note])
        try:
            subprocess.Popen(args)
        except OSError:
            hint.set_text("Could not open Voice Studio.")
            return
        win.destroy()

    for title, target in (("Voice Studio", "dictate"), ("Annotate", "annotate")):
        launch = Gtk.Button(label=title)
        launch.connect("clicked", lambda _, mode=target: open_studio(mode))
        header.add(launch)
    edit = Gtk.Button(label="Edit in Studio")
    edit.set_tooltip_text("Ctrl+E edits this note. Ctrl+Shift+A adds it to an annotation.")
    edit.connect("clicked", lambda *_: open_studio("transform", True))
    header.add(edit)
    focus = Gtk.RadioButton.new_with_label_from_widget(None, "Focus")
    studio = Gtk.RadioButton.new_with_label_from_widget(focus, "Details")
    for mode in (focus, studio):
        mode.set_mode(False)
        header.add(mode)
    studio.set_active(bool(index.preference("studio", 0)))
    refresh = Gtk.Button(label="↻  Refresh")
    header.add(refresh)
    close = Gtk.Button(label="Close")
    close.connect("clicked", lambda *_: win.destroy())
    header.add(close)
    root.add(header)
    content = Gtk.Paned()
    content.set_position(335)
    workspace = Gtk.Box(spacing=10)
    root.pack_start(workspace, True, True, 0)
    workspace.pack_start(content, True, True, 0)
    side = column()
    side.set_name("side")
    side.set_size_request(215, -1)
    workspace.add(side)
    side.add(label("✦   Key terms", "meta"))
    terms = label("", "keywords")
    terms.set_line_wrap(True)
    terms.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    terms.set_max_width_chars(22)
    side.add(terms)
    side.add(label("◷   Recording details", "meta"))
    details = label("", "hint")
    side.add(details)
    side.add(Gtk.Separator())
    side.add(label("Quick actions", "meta"))
    export_txt = Gtk.Button(label="Export text")
    export_json = Gtk.Button(label="Export JSON")
    side.add(export_txt)
    side.add(export_json)
    side.add(label("Local files   ·   SQLite", "hint"))
    left, right = column(), column()
    left.set_margin_end(12)
    right.set_margin_start(12)
    content.pack1(left, True, False)
    content.pack2(right, True, False)
    search = Gtk.SearchEntry(placeholder_text="Search dictations    Ctrl+K")
    left.add(search)
    favorites = Gtk.ToggleButton(label="★   Favorites only")
    left.add(favorites)
    model = Gtk.ListStore(str)
    items = Gtk.TreeView(model=model, headers_visible=False, enable_search=False)
    cell = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END, xpad=10, ypad=9)
    items.append_column(Gtk.TreeViewColumn("Dictations", cell, markup=0))
    selection = items.get_selection()
    selection.set_mode(Gtk.SelectionMode.BROWSE)
    left.pack_start(scroll(items), True, True, 0)
    tools = Gtk.Box(spacing=6)
    meta = label("", "meta")
    meta.set_ellipsize(Pango.EllipsizeMode.END)
    tools.pack_start(meta, True, True, 0)
    star = Gtk.Button(label="☆", name="star")
    star.set_tooltip_text("Toggle favorite")
    smaller, bigger = Gtk.Button(label="A−"), Gtk.Button(label="A+")
    tools.add(star)
    tools.add(smaller)
    tools.add(bigger)
    right.add(tools)
    player = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, name="player")
    wave_area = Gtk.DrawingArea()
    wave_area.set_size_request(110, 65)
    player.add(wave_area)
    controls = Gtk.Box(spacing=9)
    play = Gtk.Button(label="▶  Play", name="play")
    controls.add(play)
    duration = label("", "hint")
    controls.add(duration)
    position = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.1)
    position.set_draw_value(False)
    position.set_tooltip_text("Seek in recording")
    controls.pack_start(position, True, True, 0)
    player.add(controls)
    right.add(player)
    body = label("", "body")
    body.set_yalign(0)
    body.set_line_wrap(True)
    body.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    body.set_max_width_chars(25)
    sheet = scroll(body)
    sheet.set_name("sheet")
    right.pack_start(sheet, True, True, 0)
    actions = Gtk.Box(spacing=10)
    compact = Gtk.ToggleButton(label="Single line")
    compact.set_tooltip_text("Preview and copy with whitespace collapsed. Saved text stays unchanged.")
    actions.add(compact)
    words = label("", "hint")
    actions.pack_start(words, True, True, 0)
    copy = Gtk.Button(label="Copy transcript   ↵", name="copy")
    actions.add(copy)
    right.add(actions)
    help_text = "↑ ↓   Select      1–9, 0   Jump      Space   Play / pause      Ctrl +/−   Text size      Esc   Close"
    hint = label("", "hint")
    hint.set_ellipsize(Pango.EllipsizeMode.END)
    root.add(hint)
    notes = []
    current = None
    peaks = []
    lengths = {}
    size = index.preference("font", 20)
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        audio = Gst.ElementFactory.make("playbin", None)
    except (ImportError, ValueError):
        audio = None
    playing = False
    total = 0

    def change_mode(*_):
        side.set_visible(studio.get_active())
        try:
            index.save("studio", int(studio.get_active()))
        except sqlite3.Error:
            hint.set_text("The view changed for this session only.")

    def export(_, kind):
        if not current:
            return
        dialog = Gtk.FileChooserDialog(title="Export transcript", transient_for=win,
                                       action=Gtk.FileChooserAction.SAVE)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        dialog.set_current_name(datetime.fromtimestamp(current["stamp"]/1e9).strftime("Voice-%Y%m%d-%H%M%S.") + kind)
        dialog.set_do_overwrite_confirmation(True)
        try:
            if dialog.run() == Gtk.ResponseType.OK:
                data = body.get_text()
                if kind == "json":
                    data = json.dumps(dict(text=data, timestamp_ns=current["stamp"],
                                           seconds=lengths.get(current["folder"])), ensure_ascii=False, indent=2)
                Path(dialog.get_filename()).write_text(data, encoding="utf-8")
                hint.set_text("Export saved.")
        except OSError as error:
            hint.set_text(str(error))
        finally:
            dialog.destroy()

    def zoom(delta):
        nonlocal size
        size = min(48, max(14, size + delta))
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_size_new_absolute(size * Pango.SCALE))
        body.set_attributes(attrs)
        if delta:
            try:
                with index.db:
                    index.db.execute("INSERT OR REPLACE INTO preferences VALUES('font',?)", (size,))
            except sqlite3.Error:
                hint.set_text("Text size changed for this session only.")

    def draw(area, cr):
        step = area.get_allocated_width() / max(1, len(peaks))
        height = area.get_allocated_height()
        scale = height * 0.44 / max([1] + peaks)
        cr.set_line_width(max(1, step * 0.55))
        cr.set_line_cap(1)
        for i, peak in enumerate(peaks):
            color = (.29 + i / 210, .92 - i / 235, .9 + i / 1000)
            x = (i + .5) * step
            h = max(1, peak * scale)
            for width, opacity in ((1.75, .055), (.98, .12), (.54, 1)):
                cr.set_line_width(max(1, step * width))
                cr.set_source_rgba(*color, opacity)
                cr.move_to(x, height / 2 - h)
                cr.line_to(x, height / 2 + h)
                cr.stroke()

        if total and position.get_value():
            x = area.get_allocated_width() * position.get_value() / total
            cr.set_source_rgba(1, 1, 1, .9)
            cr.set_line_width(1.5)
            cr.move_to(x, 0)
            cr.line_to(x, height)
            cr.stroke()

    def stop():
        nonlocal playing
        if audio:
            audio.set_state(Gst.State.NULL)
        playing = False
        position.set_value(0)
        play.set_label("▶  Play")

    def tick():
        if playing:
            ok, ns = audio.query_position(Gst.Format.TIME)
            if ok:
                position.set_value(ns / Gst.SECOND)
        return True

    def progress(*_):
        duration.set_text(clock(position.get_value()) + " / " + clock(total))
        wave_area.queue_draw()

    def seek(_, __, value):
        if audio and audio.get_state(0)[1] != Gst.State.NULL:
            audio.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                              int(max(0, min(total, value)) * Gst.SECOND))
        return False

    def finished(_, message):
        if message.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            stop()
            if message.type == Gst.MessageType.ERROR:
                hint.set_text("Playback failed. Check your audio output.")

    def listen(*_):
        nonlocal playing
        if not current or not audio or not total:
            return
        if playing:
            audio.set_state(Gst.State.PAUSED)
            playing = False
            play.set_label("▶  Play")
        else:
            path = index.audio(current["folder"])
            if not path:
                hint.set_text("Recording unavailable. Refresh and try again.")
                return
            if audio.get_state(0)[1] == Gst.State.NULL:
                audio.set_property("uri", path.as_uri())
                audio.set_state(Gst.State.PAUSED)
                if position.get_value():
                    audio.get_state(Gst.SECOND)
                    seek(None, None, position.get_value())
            audio.set_state(Gst.State.PLAYING)
            playing = True
            play.set_label("Ⅱ  Pause")

    def preview(*_):
        if current:
            text = current["body"]
            body.set_text(" ".join(text.split()) if compact.get_active() else text)
            words.set_text(f"{len(text.split())} words")
            sheet.get_vadjustment().set_value(0)

    def select(*_):
        nonlocal current, peaks, total
        stop()
        _, row = selection.get_selected()
        current = notes[model.get_path(row)[0]] if row is not None else None
        total = 0
        terms.set_text("—")
        details.set_text("—")
        for button in (copy, star, compact, export_txt, export_json, edit):
            button.set_sensitive(bool(current))
        player.set_visible(False)
        if not current:
            meta.set_text("No matching dictations" if search.get_text() or favorites.get_active()
                          else "No dictations yet")
            body.set_text("Clear the search or turn off Favorites." if search.get_text() or favorites.get_active()
                          else "Press Start+V to dictate. Saved notes from ~/VoiceNotes appear here.")
            words.set_text("")
            return
        stamp = datetime.fromtimestamp(current["stamp"] / 1e9)
        meta.set_text(stamp.strftime("%a, %d %b %Y   ·   %H:%M:%S"))
        star.set_label("★" if current["favorite"] else "☆")
        preview()
        terms.set_text("   ".join("#" + t for t in topics(current["body"])) or "—")
        total = lengths.get(current["folder"], 0)
        details.set_text(stamp.strftime("%d %B %Y\n%H:%M:%S") + f"\n\n{len(current['body'].split())} words" +
                         ("\n" + clock(total) + "  ·  WAV" if total else "\nText only"))
        path = index.audio(current["folder"])
        if path:
            peaks, length = waveform(path)
            position.set_range(0, max(.1, total))
            progress()
            play.set_sensitive(bool(audio and length))
            player.set_visible(bool(length))
            wave_area.queue_draw()

    def choose(i):
        if 0 <= i < len(notes):
            items.set_cursor(i)
            items.scroll_to_cell(i)

    def populate(*_, keep=None):
        nonlocal notes
        model.clear()
        notes = index.find(search.get_text().strip(), favorites.get_active())
        hours = sum(lengths.get(n["folder"], 0) for n in notes) / 3600
        length = f"{hours:.1f} h" if hours >= 1 else clock(hours * 3600)
        count.set_text(f"{len(notes):,} local transcripts  ·  {length}")
        selected = 0
        for i, note in enumerate(notes):
            if note["folder"] == keep:
                selected = i
            stamp = datetime.fromtimestamp(note["stamp"] / 1e9).strftime("%d %b %Y    %H:%M")
            key = str((i + 1) % 10) if i < 10 else "  "
            flag = "  ★" if note["favorite"] else ""
            if note["folder"] in lengths:
                flag = "    " + clock(lengths[note["folder"]]) + flag
            text = GLib.markup_escape_text(" ".join(note["body"][:180].split()))
            model.append([f'<span foreground="#a4cde7" size="small">{key}     {stamp}{flag}</span>\n{text}'])
        choose(selected)
        if not notes:
            select()

    def reload(*_):
        nonlocal lengths
        hint.set_text("Temporary history. Changes won’t persist." if temporary else help_text)
        try:
            if index.refresh():
                lengths = index.lengths(index.find())
                populate()
            else:
                model.clear()
                count.set_text("  No local folder")
                select()
        except (OSError, sqlite3.Error):
            hint.set_text("History unavailable. Check ~/VoiceNotes and SQLite permissions.")

    def toggle(*_):
        if current:
            folder = current["folder"]
            try:
                index.toggle(folder)
                populate(keep=folder)
            except sqlite3.Error:
                hint.set_text("Could not save favorite.")

    def take(*_):
        if current:
            try:
                copy_text(body.get_text())
            except (OSError, subprocess.SubprocessError):
                hint.set_text("Copy failed. Check xclip or wl-copy and retry.")
                return
            win.destroy()

    def key(_, event):
        k = event.keyval
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and event.state & Gdk.ModifierType.SHIFT_MASK and k in (Gdk.KEY_A, Gdk.KEY_a):
            open_studio("annotate", True)
        elif ctrl and k == Gdk.KEY_e:
            open_studio("transform", True)
        elif k == Gdk.KEY_Escape:
            win.destroy()
        elif ctrl and k in (Gdk.KEY_f, Gdk.KEY_k):
            search.grab_focus()
        elif ctrl and k in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_minus):
            zoom(-2 if k == Gdk.KEY_minus else 2)
        elif ctrl and k == Gdk.KEY_c and not search.has_focus():
            take()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not isinstance(win.get_focus(), Gtk.Button):
            take()
        elif k in (Gdk.KEY_Down, Gdk.KEY_Up) and notes:
            path = items.get_cursor()[0]
            choose((path[0] if path else 0) + (1 if k == Gdk.KEY_Down else -1))
            items.grab_focus()
        elif k == Gdk.KEY_space and win.get_focus() == items:
            listen()
        elif search.has_focus():
            return False
        elif Gdk.KEY_0 <= k <= Gdk.KEY_9:
            choose((k - Gdk.KEY_0 - 1) % 10)
            items.grab_focus()
        elif k in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            adj = sheet.get_vadjustment()
            adj.set_value(adj.get_value() + adj.get_page_increment() * (1 if k == Gdk.KEY_Page_Down else -1))
        else:
            return False
        return True

    win.refresh = reload
    if audio:
        bus = audio.get_bus()
        bus.add_signal_watch()
        bus.connect("message", finished)
        timer = GLib.timeout_add(125, tick)
        win.connect("destroy", lambda *_: (GLib.source_remove(timer), bus.remove_signal_watch()))
    studio.connect("toggled", change_mode)
    export_txt.connect("clicked", export, "txt")
    export_json.connect("clicked", export, "json")
    position.connect("change-value", seek)
    position.connect("value-changed", progress)
    wave_area.connect("draw", draw)
    play.connect("clicked", listen)
    smaller.connect("clicked", lambda *_: zoom(-2))
    bigger.connect("clicked", lambda *_: zoom(2))
    star.connect("clicked", toggle)
    compact.connect("toggled", preview)
    refresh.connect("clicked", reload)
    search.connect("changed", populate)
    favorites.connect("toggled", populate)
    selection.connect("changed", select)
    items.connect("row-activated", take)
    copy.connect("clicked", take)
    win.connect("key-press-event", key)
    win.connect("destroy", lambda *_: (stop(), index.db.close()))
    zoom(0)
    win.show_all()
    side.set_visible(studio.get_active())
    reload()
    items.grab_focus()
    win.present()


def panel_player():
    """Drive the embedded GTK4 player through a private, line-oriented pipe."""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst, GLib
    Gst.init(None)
    folder = base64.b64decode(sys.stdin.buffer.raw.readline().strip(), validate=True).decode()
    path = library().audio(folder)
    if not path:
        return 1
    player = Gst.ElementFactory.make("playbin", None)
    player.set_property("uri", path.as_uri())
    stretch = Gst.ElementFactory.make("scaletempo", None)
    if stretch:
        player.set_property("audio-filter", stretch)
    loop = GLib.MainLoop()
    rate = 1.0

    def tick():
        msg = player.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if msg:
            print("done" if msg.type == Gst.MessageType.EOS else "error", flush=True)
            loop.quit()
            return False
        ok, ns = player.query_position(Gst.Format.TIME)
        if ok:
            print(ns // Gst.MSECOND, flush=True)
        return True

    def commands(fd, condition):
        nonlocal rate
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            loop.quit()
            return False
        buf.extend(os.read(fd, 4096))
        while b"\n" in buf:
            line, _, rest = buf.partition(b"\n")
            buf[:] = rest
            command, _, value = line.partition(b" ")
            if command == b"pause":
                player.set_state(Gst.State.PAUSED)
            elif command == b"play":
                player.set_state(Gst.State.PLAYING)
            elif command == b"volume":
                player.set_property("volume", max(0, min(100, int(value))) / 100)
            elif command in (b"seek", b"rate"):
                ok, ns = player.query_position(Gst.Format.TIME)
                if command == b"rate":
                    rate = max(50, min(200, int(value))) / 100
                else:
                    ns = max(0, int(value)) * Gst.MSECOND
                player.seek(rate, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                            Gst.SeekType.SET, max(0, ns), Gst.SeekType.NONE, -1)
        return True

    buf = bytearray()
    try:
        player.set_state(Gst.State.PAUSED)
        if player.get_state(3 * Gst.SECOND)[0] == Gst.StateChangeReturn.FAILURE:
            return 1
        GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, commands)
        GLib.timeout_add(100, tick)
        loop.run()
    finally:
        player.set_state(Gst.State.NULL)
    return 0


def main():
    if sys.argv[1:] == ["--copy-last"]:
        notes = recent(Path.home() / "VoiceNotes", 1)
        if not notes:
            return 1
        copy_text(notes[0][1])
        return 0
    if sys.argv[1:] == ["--panel-play"]:
        return panel_player()
    if sys.argv[1:] in (["--panel"], ["--panel-star"], ["--panel-wave"]):
        index = library()
        if sys.argv[1] == "--panel":
            panel_rows(index)
        else:
            folder = sys.stdin.read()
            if sys.argv[1] == "--panel-star":
                index.toggle(folder)
            else:
                path = index.audio(folder)
                if path:
                    print(",".join(map(str, waveform(path)[0])))
        return 0
    if sys.argv[1:] == ["--refresh"]:
        index = library()
        if not index.refresh():
            return 1
        print(index.db.execute("SELECT COUNT(*) FROM notes").fetchone()[0], "local transcripts")
        return 0
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk
    app = Gtk.Application(application_id="org.linuxutilities.Transcripts")

    def style(_):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, 800)

    app.connect("startup", style)
    app.connect("activate", show)
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
