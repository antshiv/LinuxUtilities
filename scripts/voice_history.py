"""Browse local final transcripts without starting a recorder or a model."""
import os
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys


def recent(root, limit=10):
    candidates = []
    try:
        folders = list(root.iterdir())
    except OSError:
        return []
    for folder in folders:
        path = folder / "transcript.txt"
        try:
            if folder.is_symlink() or path.is_symlink() or not path.is_file():
                continue
            candidates.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    notes = []
    for stamp, path in sorted(candidates, reverse=True):
        try:
            text = path.read_text(encoding="utf-8").rstrip("\r\n")
            if text.strip() and "\0" not in text:
                notes.append((datetime.fromtimestamp(stamp / 1e9), text))
                if len(notes) == limit:
                    break
        except (OSError, ValueError, OverflowError):
            continue
    return notes


def copy_text(text):
    command = (["wl-copy"] if os.getenv("WAYLAND_DISPLAY") and shutil.which("wl-copy")
               else ["xclip", "-selection", "clipboard", "-in"])
    subprocess.run(command, input=text.encode(), stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=5, start_new_session=True)


CSS = b"""
window, box, list, row, scrolledwindow, viewport { background: #101926; color: #eef5ff; }
#heading { font-size: 21px; font-weight: bold; }
#hint { color: #9aafc6; font-size: 13px; }
#number { color: #65e8dc; font-size: 16px; font-weight: bold; }
#meta { color: #75dbec; font-weight: bold; font-size: 13px; }
#sheet, #sheet viewport, #sheet label { background: #182639; border-radius: 12px; }
#body { font-size: 16px; padding: 16px; }
row { border-radius: 8px; border-left: 3px solid transparent; padding: 3px 6px; }
row box { background: transparent; }
row:hover { background: #192c40; }
row:selected { background: #203f55; border-color: #52e0d7; }
row:selected #hint { color: #cee5fa; }
button { border: none; border-radius: 8px; background: #243449; color: #eef5ff;
         box-shadow: none; text-shadow: none; padding: 9px 16px; font-weight: bold; }
button:hover { background: #354961; }
button#copy { background: #57dfd0; color: #09202d; }
button#copy:hover { background: #89f8e7; }
button:disabled { opacity: 0.45; }
"""


def show(app):
    from gi.repository import Gtk, Gdk, Pango
    notes = recent(Path.home() / "VoiceNotes")
    old = app.get_active_window()
    win = Gtk.ApplicationWindow(application=app, title="Transcript history")
    win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_default_size(850, 585)
    win.set_border_width(18)

    def label(text, style, compact=False):
        w = Gtk.Label(label=text, xalign=0, name=style)
        if compact:
            w.set_ellipsize(Pango.EllipsizeMode.END)
            w.set_width_chars(12)
        return w

    def scroll(child):
        area = Gtk.ScrolledWindow()
        area.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        area.add(child)
        return area

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    win.add(root)
    header = Gtk.Box(spacing=14)
    header.pack_start(label("Transcript history", "heading"), True, True, 0)
    header.add(label("LOCAL   /   " + str(len(notes)) + " RECENT", "meta"))
    root.pack_start(header, False, False, 0)
    content = Gtk.Box(spacing=18)
    root.pack_start(content, True, True, 0)
    items = Gtk.ListBox()
    items.set_selection_mode(Gtk.SelectionMode.BROWSE)
    items.set_activate_on_single_click(False)
    left = scroll(items)
    left.set_size_request(310, -1)
    content.pack_start(left, False, True, 0)
    right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    content.pack_start(right, True, True, 0)
    meta = label("No transcripts yet", "meta")
    right.pack_start(meta, False, False, 0)
    body = label("Completed dictations from ~/VoiceNotes will appear here.", "body")
    body.set_yalign(0)
    body.set_line_wrap(True)
    body.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    body.set_max_width_chars(36)
    body.set_lines(-1)
    sheet = scroll(body)
    sheet.set_name("sheet")
    right.pack_start(sheet, True, True, 0)
    footer = Gtk.Box(spacing=10)
    root.pack_start(footer, False, False, 0)
    hint = label("↑ ↓  Select    ·    1–9, 0  Jump    ·    Esc  Close", "hint")
    footer.pack_start(hint, True, True, 0)
    close = Gtk.Button(label="Close")
    close.connect("clicked", lambda *_: win.destroy())
    footer.add(close)
    copy = Gtk.Button(label="Copy transcript   ↵", name="copy")
    copy.set_sensitive(bool(notes))
    footer.add(copy)

    def select(_, row):
        if row is None:
            return
        stamp, text = notes[row.get_index()]
        meta.set_text(stamp.strftime("%a, %d %b  ·  %H:%M:%S") + f"     /     {len(text.split())} words")
        body.set_text(text)
        sheet.get_vadjustment().set_value(0)

    def take(*_):
        row = items.get_selected_row()
        if row is None:
            return
        try:
            copy_text(notes[row.get_index()][1])
        except (OSError, subprocess.SubprocessError):
            hint.set_text("Copy failed. Check xclip or wl-copy and retry.")
            return
        win.destroy()

    def choose(index):
        row = items.get_row_at_index(index)
        if row is not None:
            items.select_row(row)
            row.grab_focus()

    def key(_, event):
        k = event.keyval
        if k == Gdk.KEY_Escape:
            win.destroy()
        elif k in (Gdk.KEY_c, Gdk.KEY_C) and event.state & Gdk.ModifierType.CONTROL_MASK:
            take()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and win.get_focus() != close:
            take()
        elif Gdk.KEY_0 <= k <= Gdk.KEY_9:
            choose((k - Gdk.KEY_0 - 1) % 10)
        elif k in (Gdk.KEY_Down, Gdk.KEY_Up) and notes:
            choose(items.get_selected_row().get_index() + (1 if k == Gdk.KEY_Down else -1))
        elif k in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            adj = sheet.get_vadjustment()
            adj.set_value(adj.get_value() + adj.get_page_increment() * (1 if k == Gdk.KEY_Page_Down else -1))
        else:
            return False
        return True

    for i, (stamp, text) in enumerate(notes):
        row = Gtk.Box(spacing=10)
        number = label(str((i + 1) % 10), "number")
        number.set_width_chars(2)
        row.add(number)
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        lines.add(label(stamp.strftime("%d %b   %H:%M:%S"), "hint"))
        lines.add(label(" ".join(text.split())[:160], "snippet", True))
        row.pack_start(lines, True, True, 0)
        items.add(row)
    items.connect("row-selected", select)
    items.connect("row-activated", take)
    copy.connect("clicked", take)
    win.connect("key-press-event", key)
    win.show_all()
    if old:
        old.destroy()
    if notes:
        choose(0)
        select(items, items.get_selected_row())
    win.present()


def main():
    import gi
    gi.require_version("Gtk", "3.0")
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
