#!/usr/bin/python3
"""Local, date-indexed drafts for the LinuxUtilities calendar."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import uuid

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango
try:
    gi.require_version("GtkSource", "4")
    from gi.repository import GtkSource
except (ValueError, ImportError):
    GtkSource = None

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
window, #pad, popover, calendar, menu { background: #121c25; color: #e2eef4; }
#pad { font: 14px Sans; }
#top { padding: 12px 16px; background: linear-gradient(105deg,#19232f,#19353c); }
#heading { font-size: 17px; font-weight: bold; }
#caption, #count, #position, #status { color: #a7bfcc; font-size: 13px; }
#section { color: #9db8c7; font-size: 11px; font-weight: bold; letter-spacing: 1px; margin: 14px 6px 6px; }
#rail { background: linear-gradient(#192631,#182b34); padding: 0 9px 10px; }
#tabs, #foot { background: #1c2a34; border-top: 1px solid #324651; padding: 6px 10px; }
#tabs { border-bottom: 1px solid #324651; }
button, entry { background: #223641; color: #dcebf2; border: 1px solid #38505c; border-radius: 6px;
 padding: 5px 9px; font: 14px Sans; text-shadow: none; box-shadow: none; min-height: 19px; min-width: 10px; }
#item, #tool, #tab { background: transparent; border-color: transparent; }
#item { padding: 6px; }
button:hover, #item:hover, #tool:hover, #tab:hover, menuitem:hover { background: #2a4553; }
button:checked, #current, #active-tab { background: #2b4753; color: #91f5ff; }
#active-tab { border: none; border-bottom: 2px solid #6ae7ed; }
button:disabled { color: #718591; }
#record, calendar:selected, #badge { background: #7ce6ed; color: #102a35; border-color: #7ce6ed; }
#badge { font-size: 11px; font-weight: bold; padding: 2px 8px; border-radius: 4px; }
#record:hover { background: #b8f5fa; }
#tools { background: #23333f; border: 1px solid #435964; border-radius: 18px; padding: 2px 6px; }
#tools button { border-radius: 13px; padding: 3px 7px; }
textview, textview text, #sheet { background: #111a22; color: #dfedf5; caret-color: #6ef4ff; font: 15px Monospace; }
textview text selection, entry selection { background: #305671; color: white; }
#plain, #plain text { font-family: Sans; }
#preview, #preview text { background: #15212a; font: 16px Sans; }
#scratch, #scratch text { background: #182a33; font: 14px Sans; }
separator { background: #354753; min-width: 1px; min-height: 1px; }
calendar { font-size: 13px; padding: 3px; border: 1px solid #35505d; border-radius: 8px; background: #14232e; }
calendar.header { color: #8cf0f3; background: #203641; }
calendar.highlight { color: #88c8db; }
calendar:indeterminate { color: #647e8c; }
expander title { padding: 10px 2px; color: #a7c6d4; font-size: 12px; font-weight: bold; letter-spacing: 1px; }
expander title:hover { color: #85f3fa; }
#event { padding: 5px 6px; margin: 2px; background: #213946; border-left: 3px solid #76dce4; border-radius: 4px; }
#time { color: #8deaf2; font: bold 12px Monospace; }
paned.horizontal > separator { min-width: 6px; background: #304654; }
paned.vertical > separator { min-height: 6px; background: #304654; }
paned > separator:hover { background: #6edce7; }
"""


def column(*widgets, name=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    if name:
        box.set_name(name)
    for widget in widgets:
        box.pack_start(widget, False, False, 0)
    return box


def bar(*widgets, name=None, spacing=5):
    box = Gtk.Box(spacing=spacing)
    if name:
        box.set_name(name)
    for widget in widgets:
        box.pack_start(widget, False, False, 0)
    return box


def scroll(widget, horizontal=False):
    view = Gtk.ScrolledWindow()
    view.set_policy(Gtk.PolicyType.AUTOMATIC if horizontal else Gtk.PolicyType.NEVER,
                    Gtk.PolicyType.NEVER if horizontal else Gtk.PolicyType.AUTOMATIC)
    view.add(widget)
    return view


def section(text):
    return Gtk.Label(label=text, xalign=0, name="section")


def clipped(text, width):
    return Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=width)


def empty(box):
    for child in box.get_children():
        child.destroy()


HEADING = re.compile(r"^(#{1,6})\s+(.+)")
INLINE = re.compile(r"(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*)")


class Pad(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="LinuxUtilities Day Notes")
        self.set_role("linuxutilities-notes")
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        display = self.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_workarea()
        self.set_default_size(min(1210, area.width - 40), min(740, area.height - 48))
        self.set_position(Gtk.WindowPosition.CENTER)
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), style, 700)
        root = column(name="pad")
        self.add(root)
        self.pending = self.render_timer = 0
        self.loading = self.dirty = False
        self.path = self.proc = None
        self.mode = self.saved = ""
        self.opened = []
        self.head = Gtk.Label(name="heading", xalign=0)
        self.head.set_ellipsize(Pango.EllipsizeMode.END)
        self.caption = clipped("", 60)
        self.caption.set_name("caption")
        self.pin = Gtk.ToggleButton(label="Pin")
        self.pin.set_tooltip_text("Stay above windows on every workspace")
        self.pin.connect("toggled", self.pinned)
        self.record = self.button("Talk", self.talk)
        self.record.set_focus_on_click(False)
        self.record.set_name("record")
        self.record.set_tooltip_text("Start+V · Review dictation, then insert at the cursor. Ctrl+Shift+D starts direct recording.")
        self.read = self.button("Read aloud", self.speak)
        self.read.set_focus_on_click(False)
        self.read.set_tooltip_text("Start+Shift+V · Open the voice reader for the selection or note")
        self.full = self.button("", self.toggle_fullscreen)
        self.full.set_always_show_image(True)
        self.full.set_image(Gtk.Image.new_from_icon_name("view-fullscreen-symbolic", Gtk.IconSize.BUTTON))
        self.full.set_tooltip_text("Fullscreen · F11 or Start+F")
        self.connect("window-state-event", self.window_state)
        files = self.button("Files", self.files)
        for button, icon in [(self.record,"audio-input-microphone-symbolic"),
                             (self.read,"audio-volume-high-symbolic"), (files,"folder-symbolic")]:
            button.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
            button.set_always_show_image(True)
        top = bar(Gtk.Image.new_from_icon_name("text-x-generic-symbolic", Gtk.IconSize.LARGE_TOOLBAR),
                  name="top", spacing=10)
        top.pack_start(column(self.head, self.caption), True, True, 0)
        for button in (self.record, self.read, files, self.pin, self.full):
            button.set_valign(Gtk.Align.CENTER)
            top.add(button)
        root.add(top)
        self.layout_path = NOTES / ".display" / "panes.json"
        self.layout_timer = 0
        self.layout = {}
        try:
            data = json.loads(self.layout_path.read_text())
            if isinstance(data, dict):
                self.layout = {k: v for k, v in data.items() if type(v) in (int, bool)}
        except (OSError, ValueError):
            pass
        self.folds = {}
        self.events_path = NOTES.parent / "calendar" / "events.ini"
        self.events = {}
        self.agenda = column()
        self.calendar = Gtk.Calendar()
        self.calendar.connect("day-selected", self.select_date)
        self.calendar.connect("month-changed", self.mark_dates)
        self.calendar.set_tooltip_text("Select a date to open its note. Bold days have notes or appointments.")
        self.today = self.button("Today", lambda *_: self.open_day(dt.date.today()))
        self.today.set_name("item")
        self.connect("focus-in-event", self.refresh_events)
        self.drafts = Gtk.ComboBoxText()
        self.drafts.connect("changed", self.choose)
        self.new = self.button("+ Draft", self.new_draft)
        self.tabs = bar()
        self.find = Gtk.SearchEntry(placeholder_text="Find in note…", width_chars=17)
        self.find.connect("activate", self.find_next)
        self.find.connect("search-changed", self.find_next)
        self.format = Gtk.ComboBoxText()
        self.format.append("text", "Plain text")
        self.format.append("md", "Markdown")
        self.format.set_tooltip_text("Display mode for this note. The saved text stays unchanged.")
        self.format.set_active(0)
        self.format.connect("changed", self.change_format)
        self.views = {}
        for name in ("Edit", "Split", "Preview"):
            btn = Gtk.RadioButton.new_with_label_from_widget(self.views.get("Edit"), name)
            btn.set_mode(False)
            btn.connect("toggled", self.set_view, name)
            self.views[name] = btn
        self.notes = column()
        self.open_planner = self.button("Open calendar ↗", self.open_calendar)
        self.open_planner.set_name("item")
        self.open_planner.set_tooltip_text("Manage this day's appointments in Control Center")
        links = bar(self.today, self.open_planner)
        links.set_halign(Gtk.Align.CENTER)
        dates = column(self.calendar, links)
        navigation = column(self.fold("Calendar", dates), Gtk.Separator(),
                            self.fold("Schedule", self.agenda), Gtk.Separator(),
                            self.fold("Notes & drafts", self.notes), name="rail")
        self.left = scroll(navigation)
        self.outline = column()
        self.outline_panel = self.fold("Outline", scroll(self.outline))
        self.scratch_panel = column()
        self.scratch = Gtk.TextView(name="scratch", wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=6,
                                    right_margin=6, top_margin=8, pixels_below_lines=5)
        self.scratch.get_accessible().set_name("Local scratchpad")
        self.scratch_path = NOTES / "scratchpad.txt"
        self.scratch_saved = ""
        self.scratch_pending = 0
        self.scratch_dirty = False
        self.scratch_panel.pack_start(scroll(self.scratch), True, True, 0)
        self.scratch_status = Gtk.Label(label="Local  ·  Shared across days", xalign=0, name="caption")
        self.scratch_status.set_ellipsize(Pango.EllipsizeMode.END)
        self.scratch_panel.add(self.scratch_status)
        self.scratch_fold = self.fold("Quick scratchpad", self.scratch_panel)
        self.context = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self.context.pack1(self.outline_panel, True, False)
        self.context.pack2(self.scratch_fold, True, False)
        self.right = column(name="rail")
        self.right.pack_start(self.context, True, True, 0)
        self.right.set_size_request(160, -1)
        try:
            if self.scratch_path.exists():
                self.scratch_saved = self.scratch_path.read_text(encoding="utf8")
            self.scratch.get_buffer().set_text(self.scratch_saved)
            self.scratch.get_buffer().connect("changed", self.scratch_changed)
        except (OSError, UnicodeError):
            self.scratch.set_editable(False)
            self.scratch_status.set_text("Cannot read scratchpad")
        controls = bar(name="tabs")
        for rail, icon, tip in [(self.left, "sidebar-show-symbolic", "Notes and dates"),
                                (self.right, "view-list-symbolic", "Outline and scratchpad")]:
            toggle = Gtk.ToggleButton()
            toggle.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
            toggle.set_tooltip_text(tip)
            toggle.set_active(True)
            toggle.connect("toggled", self.toggle_rail, rail)
            controls.add(toggle)
            if rail is self.left:
                self.left_toggle = toggle
                controls.pack_start(scroll(self.tabs, True), True, True, 0)
                for widget in (self.new, self.format, *self.views.values(), self.find):
                    controls.add(widget)
            else:
                self.right_toggle = toggle
        root.add(controls)
        self.editor = GtkSource.View() if GtkSource else Gtk.TextView()
        self.editor.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.editor.get_accessible().set_name("Note text")
        self.buf = self.editor.get_buffer()
        if GtkSource:
            self.editor.set_show_line_numbers(True)
            self.editor.set_highlight_current_line(True)
            self.editor.set_auto_indent(True)
            schemes = GtkSource.StyleSchemeManager()
            schemes.prepend_search_path(str(HERE.parent / "assets/notes"))
            self.buf.set_style_scheme(schemes.get_scheme("linuxutilities-lagoon") or schemes.get_scheme("oblivion"))
        self.preview = Gtk.TextView(name="preview", editable=False, cursor_visible=False,
                                    wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.preview.get_accessible().set_name("Formatted note preview")
        for view in (self.editor, self.preview):
            view.set_left_margin(18)
            view.set_right_margin(18)
            view.set_top_margin(18)
            view.set_bottom_margin(30)
            view.set_pixels_below_lines(5)
            buf = view.get_buffer()
            buf.create_tag("heading", foreground="#77e2ee", weight=700, scale=1.16 if view == self.preview else 1)
            buf.create_tag("bold", weight=700, foreground="#ffce82")
            buf.create_tag("italic", style=Pango.Style.ITALIC)
            buf.create_tag("code", foreground="#efbc7b", family="Monospace")
            buf.create_tag("quote", foreground="#90c4d3")
        self.buf.connect("changed", self.changed)
        self.buf.connect("notify::cursor-position", self.cursor)
        self.edit_scroll = scroll(self.editor)
        self.preview_scroll = scroll(self.preview)
        for pane in (self.edit_scroll, self.preview_scroll):
            pane.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.AUTOMATIC)
            pane.set_min_content_width(140)
        self.tools = bar(name="tools", spacing=2)
        self.tools.set_halign(Gtk.Align.CENTER)
        for label, marker, tip in [("B","**","Bold"), ("I","*","Italic"), ("H1","# ","Heading"),
                                   ("H2","## ","Subheading"), ("• List","- ","Bullet list"),
                                   ("☑ Task","- [ ] ","Checklist"), ("❯","> ","Quote"), ("{ }","`","Code")]:
            btn = self.button(label, lambda _, m=marker: self.format_text(m))
            btn.set_name("tool")
            btn.set_tooltip_text(tip)
            self.tools.add(btn)
        self.canvas = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.canvas.pack1(self.edit_scroll, True, False)
        self.canvas.pack2(self.preview_scroll, True, False)
        center = column()
        center.pack_start(self.canvas, True, True, 0)
        center.pack_start(self.tools, False, False, 10)
        self.outer = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.inner = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.outer.pack1(self.left, False, False)
        self.outer.pack2(self.inner, True, False)
        self.inner.pack1(center, True, False)
        self.inner.pack2(self.right, False, False)
        self.outer.set_position(self.layout.get("left_width", 269))
        for pane, name in [(self.outer, "left_width"), (self.inner, "right_width"),
                           (self.context, "outline_height"), (self.canvas, "split")]:
            pane.connect("notify::position", self.track_drag, name)
        self.inner.connect("size-allocate", self.place_right)
        self.context.connect("size-allocate", self.place_context)
        root.pack_start(self.outer, True, True, 0)
        self.count = Gtk.Label(name="count")
        self.position = Gtk.Label(name="position")
        self.status = Gtk.Label(name="status", xalign=0, ellipsize=Pango.EllipsizeMode.END)
        foot = bar(Gtk.Label(label="LOCAL", name="badge"), self.count, name="foot", spacing=15)
        foot.pack_start(self.status, True, True, 0)
        foot.add(self.position)
        self.zoom_style = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), self.zoom_style, 710)
        self.smaller = self.button("−", lambda *_: self.set_zoom(self.zoom - 10))
        self.reset_zoom = self.button("100%", lambda *_: self.set_zoom(100))
        self.larger = self.button("+", lambda *_: self.set_zoom(self.zoom + 10))
        for button, tip in [(self.smaller,"Smaller text · Ctrl+−"), (self.reset_zoom,"Reset text size · Ctrl+0"),
                            (self.larger,"Larger text · Ctrl++")]:
            button.set_tooltip_text(tip)
            button.set_focus_on_click(False)
        foot.add(bar(self.smaller, self.reset_zoom, self.larger))
        self.zoom_path = NOTES / ".display" / "zoom"
        try:
            zoom = int(self.zoom_path.read_text())
        except (ValueError, OSError):
            zoom = 100
        self.set_zoom(zoom, save=False)
        for view in (self.editor, self.preview, self.scratch):
            view.connect("scroll-event", self.zoom_wheel)
        root.add(foot)
        self.connect("delete-event", self.close_request)
        self.connect("destroy", self.cleanup)
        self.compact = None
        self.adjusting = False
        self.right_placed = self.context_placed = False
        self.connect("size-allocate", self.resize_rails)
        self.connect("key-press-event", self.keys)
        self.show_all()
        self.refresh_events()
        self.set_view(self.views["Edit"], "Edit")
        self.pin.set_active(True)

    def toggle_fullscreen(self, *_):
        if self.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
            self.unfullscreen()
        else:
            self.fullscreen()

    def window_state(self, _, event):
        active = bool(event.new_window_state & Gdk.WindowState.FULLSCREEN)
        icon = "view-restore-symbolic" if active else "view-fullscreen-symbolic"
        self.full.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        self.full.set_tooltip_text("Exit fullscreen · F11 or Esc" if active else "Fullscreen · F11 or Start+F")

    def set_zoom(self, value, save=True):
        self.zoom = max(70, min(300, value))
        self.reset_zoom.set_label(f"{self.zoom}%")
        self.smaller.set_sensitive(self.zoom > 70)
        self.larger.set_sensitive(self.zoom < 300)
        size = round(15 * self.zoom / 100)
        self.zoom_style.load_from_data(f"""
            #pad textview, #pad textview text {{ font-size: {size}px; }}
            #pad #preview, #pad #preview text {{ font-size: {size + 1}px; }}
            #pad #scratch, #pad #scratch text {{ font-size: {size}px; }}
        """.encode())
        if save:
            try:
                write_note(self.zoom_path, str(self.zoom))
            except OSError:
                self.status.set_text("Zoom changed for this session only.")

    def zoom_wheel(self, _, event):
        if not event.state & Gdk.ModifierType.CONTROL_MASK:
            return False
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            _, _, delta = event.get_scroll_deltas()
        else:
            delta = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.DOWN: 1}.get(event.direction, 0)
        if delta:
            self.set_zoom(self.zoom + (10 if delta < 0 else -10))
        return True

    def change_format(self, *_):
        markdown = self.format.get_active_id() == "md"
        self.editor.set_name("markdown" if markdown else "plain")
        if GtkSource:
            self.editor.set_show_line_numbers(markdown)
            self.editor.set_highlight_current_line(markdown)
            self.editor.set_auto_indent(markdown)
        if not markdown:
            self.views["Edit"].set_active(True)
        for button in self.views.values():
            button.set_visible(markdown)
        self.tools.set_visible(markdown and not self.views["Preview"].get_active())
        self.outline_panel.set_visible(markdown)
        self.context_placed = False
        if not self.loading and self.path:
            try:
                write_note(self.mode_path(), self.format.get_active_id())
            except OSError:
                self.status.set_text("Display mode changed for this session only.")
            self.render()
            self.editor.grab_focus()

    def mode_path(self):
        return NOTES / ".display" / self.path.name

    def fold(self, key, widget):
        expander = Gtk.Expander(label=key.upper())
        widget.set_vexpand(key in ("Outline", "Quick scratchpad"))
        expander.add(widget)
        expander.set_expanded(bool(self.layout.get(key, True)))
        expander.connect("notify::expanded", self.fold_changed, key)
        self.folds[key] = expander
        return expander

    def fold_changed(self, expander, _, key):
        self.layout[key] = expander.get_expanded()
        self.context_placed = False
        self.save_layout()

    def save_layout(self):
        try:
            write_note(self.layout_path, json.dumps(self.layout))
        except OSError:
            self.status.set_text("Pane layout changed for this session only.")

    def track_drag(self, pane, _, name):
        event = Gtk.get_current_event()
        if not event or event.type not in (Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.KEY_PRESS,
                                            Gdk.EventType.BUTTON_RELEASE):
            return
        position = pane.get_position()
        if pane == self.inner:
            position = pane.get_allocated_width() - position
        if pane == self.canvas:
            position = round(100 * position / max(1, pane.get_allocated_width()))
        self.layout[name] = position
        if self.layout_timer:
            GLib.source_remove(self.layout_timer)
        self.layout_timer = GLib.timeout_add(400, self.finish_drag)

    def finish_drag(self):
        self.layout_timer = 0
        self.save_layout()
        return False

    def place_right(self, pane, allocation):
        if self.right.get_visible() and not self.right_placed and allocation.width > 1:
            self.right_placed = True
            pane.set_position(max(0, allocation.width - self.layout.get("right_width", 238)))

    def place_context(self, pane, allocation):
        if not self.outline_panel.get_visible() or self.context_placed or allocation.height <= 1:
            return
        self.context_placed = True
        if not self.outline_panel.get_expanded():
            position = 0
        elif not self.scratch_fold.get_expanded():
            position = allocation.height
        else:
            position = self.layout.get("outline_height", allocation.height // 2)
        pane.set_position(position)

    def toggle_rail(self, button, rail):
        active = button.get_active()
        if rail == self.right:
            self.right_placed = False
        rail.set_visible(active)
        if not self.adjusting:
            self.layout["left" if rail == self.left else "right"] = active
            self.save_layout()

    def resize_rails(self, _, allocation):
        level = 2 if allocation.width < 830 else 1 if allocation.width < 1000 else 0
        if self.compact != level:
            self.compact = level
            self.adjusting = True
            self.left_toggle.set_active(level < 2 and bool(self.layout.get("left", True)))
            self.right_toggle.set_active(level == 0 and bool(self.layout.get("right", True)))
            self.adjusting = False

    def open_calendar(self, *_):
        if not self.flush():
            return
        binary = HERE.parent / "build/bin/linux_control_center"
        if not binary.is_file():
            binary = Path.home() / "Programs/bin/linux_control_center"
        try:
            sp.Popen([str(binary), str(HERE.parent), "--panel", "calendar", "--calendar-date", str(self.day)])
            self.status.set_text("Calendar opened. Return here to refresh your schedule.")
            self.set_keep_above(False)
        except OSError:
            self.status.set_text("Could not start Control Center. Check the installation.")

    def refresh_events(self, *_):
        self.set_keep_above(self.pin.get_active())
        events = {}
        unavailable = False
        if self.events_path.exists():
            data = GLib.KeyFile()
            try:
                data.load_from_file(str(self.events_path), GLib.KeyFileFlags.NONE)
                for key in sorted(data.get_groups()[0]):
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3])", key):
                        continue
                    title = data.get_string(key, "title")
                    try:
                        hours = max(1, min(4, data.get_integer(key, "duration")))
                    except GLib.Error:
                        hours = 1
                    events.setdefault(key[:10], []).append((int(key[11:]), hours, title))
            except GLib.Error:
                unavailable = True
        self.events = events
        self.events_unavailable = unavailable
        self.mark_dates()
        if hasattr(self, "day"):
            self.show_agenda()
        return False

    def show_agenda(self):
        empty(self.agenda)
        entries = self.events.get(str(self.day), [])
        if not entries:
            message = "Calendar unavailable" if self.events_unavailable else "No appointments"
            self.agenda.add(Gtk.Label(label=message, xalign=0, margin=6, name="caption"))
        for hour, duration, title in entries:
            row = bar(Gtk.Label(label=f"{hour:02}:00", name="time"), name="event", spacing=9)
            row.pack_start(clipped(title, 22), True, True, 0)
            row.set_tooltip_text(f"{hour:02}:00 – {hour+duration:02}:00   {title}")
            self.agenda.add(row)
        self.agenda.show_all()

    def cleanup(self, *_):
        Gtk.StyleContext.remove_provider_for_screen(self.get_screen(), self.zoom_style)
        for timer in (self.render_timer, self.pending, self.scratch_pending, self.layout_timer):
            if timer:
                GLib.source_remove(timer)

    def scratch_changed(self, *_):
        self.scratch_dirty = True
        self.scratch_status.set_text("Saving…")
        if self.scratch_pending:
            GLib.source_remove(self.scratch_pending)
        self.scratch_pending = GLib.timeout_add(350, self.save_scratch)

    def save_scratch(self):
        self.scratch_pending = 0
        if not self.scratch_dirty:
            return False
        buf = self.scratch.get_buffer()
        text = buf.get_text(*buf.get_bounds(), True)
        try:
            path = self.scratch_path
            current = path.read_text(encoding="utf8") if path.exists() else ""
            if current != self.scratch_saved:
                path = NOTES / f"scratchpad-recovered-{uuid.uuid4().hex[:8]}.txt"
            write_note(path, text)
            self.scratch_path = path
            self.scratch_saved = text
            self.scratch_dirty = False
            self.scratch_status.set_text("Saved locally" if path.name == "scratchpad.txt" else "Saved recovery copy")
        except (UnicodeError, OSError):
            self.scratch_status.set_text("Scratchpad save failed")
        return False

    def set_view(self, button, name):
        if not button.get_active():
            return
        self.edit_scroll.set_visible(name != "Preview")
        self.tools.set_visible(name != "Preview")
        self.preview_scroll.set_visible(name != "Edit")
        if name == "Split":
            self.canvas.set_position(self.canvas.get_allocated_width() * self.layout.get("split", 50) // 100)
        if name != "Edit":
            self.render()

    def jump(self, line):
        if self.views["Preview"].get_active():
            view = self.preview
        else:
            view = self.editor
        buf = view.get_buffer()
        pos = buf.get_iter_at_line(line)
        buf.place_cursor(pos)
        view.scroll_to_iter(pos, 0, True, 0, 0.1)
        view.grab_focus()

    def find_next(self, entry):
        query = entry.get_text()
        if not query:
            return
        if self.views["Preview"].get_active():
            self.views["Edit"].set_active(True)
        start = self.buf.get_iter_at_mark(self.buf.get_insert())
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE
        match = start.forward_search(query, flags, None) or self.buf.get_start_iter().forward_search(query, flags, None)
        if match:
            self.buf.select_range(match[1], match[0])
            self.editor.scroll_to_iter(match[0], 0.1, False, 0, 0)
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY,
                                      "edit-find-symbolic" if match else "dialog-warning-symbolic")

    def format_text(self, marker):
        buf = self.buf
        pos = buf.get_iter_at_mark(buf.get_insert())
        a, b = buf.get_selection_bounds() or (pos, pos.copy())
        inline = not marker.endswith(" ")
        if not inline:
            a.set_line_offset(0)
            if b.starts_line() and b.compare(a) > 0:
                b.backward_char()
            if not b.ends_line():
                b.forward_to_line_end()
        text = buf.get_text(a, b, True)
        new = marker + text + marker if inline else "\n".join(marker + line for line in text.split("\n"))
        offset = a.get_offset()
        buf.begin_user_action()
        buf.delete(a, b)
        buf.insert(buf.get_iter_at_offset(offset), new)
        buf.end_user_action()
        buf.place_cursor(buf.get_iter_at_offset(offset + len(new) - (len(marker) if inline else 0)))
        self.editor.grab_focus()

    def cursor(self, *_):
        pos = self.buf.get_iter_at_mark(self.buf.get_insert())
        self.position.set_text(f"Ln {pos.get_line()+1}   Col {pos.get_line_offset()+1}    ·    UTF-8")

    def navigate(self, path):
        if self.proc or path == self.path or not self.flush():
            return
        day = dt.date.fromisoformat(path.name[:10])
        if day != self.day:
            self.open_day(day, path.stem)
            return
        if path.stem not in (row[1] for row in self.drafts.get_model()):
            self.drafts.append(path.stem, "Draft " + path.stem[11:])
        if self.drafts.get_active_id() != path.stem:
            self.drafts.set_active_id(path.stem)

    def close_tab(self, path):
        if self.proc or not self.flush():
            return
        if path == self.path:
            other = next((p for p in reversed(self.opened) if p != path), None)
            if other is None:
                return
            self.navigate(other)
            if self.path != other:
                return
        self.opened.remove(path)
        self.navigation()

    def navigation(self):
        empty(self.tabs)
        empty(self.notes)
        if self.path not in self.opened:
            self.opened.append(self.path)
        self.caption.set_text(str(self.path).replace(str(Path.home()), "~", 1))
        self.head.set_text("LinuxUtilities   /   Day Notes    ·    " + self.day.strftime("%a, %b %-d"))
        def link(path, tab=False):
            current = path == self.path
            btn = self.button("", lambda _: self.navigate(path))
            btn.remove(btn.get_child())
            name = path.stem
            if len(name) == 10:
                title = "Daily note" if not tab and name == str(self.day) else name
            else:
                title = "Draft " + name[11:]
            icon = Gtk.Image.new_from_icon_name("text-x-generic-symbolic", Gtk.IconSize.MENU)
            btn.add(bar(icon, clipped(title, 16 if tab else 19)))
            btn.set_tooltip_text(path.name)
            btn.set_name(("active-tab" if current else "tab") if tab else ("current" if current else "item"))
            return btn
        for path in self.opened:
            tab = bar(link(path, True), spacing=0)
            if len(self.opened) > 1:
                close = self.button("×", lambda _, p=path: self.close_tab(p))
                close.set_name("tool")
                close.set_tooltip_text("Close tab and keep the file")
                tab.add(close)
            self.tabs.add(tab)

        for row in self.drafts.get_model():
            self.notes.add(link(NOTES / (row[1] + ".txt")))
        self.notes.add(section("RECENT DAYS"))
        dates = set()
        for path in NOTES.glob("????-??-??*.txt"):
            try:
                day = dt.date.fromisoformat(path.name[:10])
            except ValueError:
                continue
            if day != self.day:
                dates.add(day)
        for day in sorted(dates, reverse=True)[:15]:
            self.notes.add(link(NOTES / f"{day}.txt"))
        if not dates:
            self.notes.add(Gtk.Label(label="Use the calendar above", name="caption"))
        self.notes.show_all()
        self.tabs.show_all()

    def render(self):
        if self.render_timer:
            GLib.source_remove(self.render_timer)
            self.render_timer = 0
        if not self.path:
            return False
        text = self.buf.get_text(*self.buf.get_bounds(), True)
        for tag in ("heading", "bold", "italic", "code", "quote"):
            self.buf.remove_tag_by_name(tag, *self.buf.get_bounds())
        if self.format.get_active_id() == "text":
            return False
        preview = self.preview.get_buffer() if self.preview_scroll.get_visible() else None
        if preview:
            preview.set_text("")
        headings = []
        offset = 0
        for index, line in enumerate(text.split("\n")):
            heading = HEADING.match(line)
            if heading:
                headings.append((index, heading[1], heading[2]))
            tag = "heading" if heading else "quote" if line.startswith("> ") else None
            if tag:
                self.buf.apply_tag_by_name(tag, self.buf.get_iter_at_offset(offset),
                                           self.buf.get_iter_at_offset(offset + len(line)))
            if preview:
                if index:
                    preview.insert(preview.get_end_iter(), "\n")
                content = heading[2] if heading else line
                for prefix, symbol in [("- [ ] ", "☐  "), ("- [x] ", "☑  "), ("- ", "•  "), ("> ", "▎ ")]:
                    if content.startswith(prefix):
                        content = symbol + content[len(prefix):]
                        break
                for part in INLINE.split(content):
                    kind = tag
                    if INLINE.fullmatch(part):
                        kind = "code" if part.startswith("`") else "bold" if part.startswith("**") else "italic"
                        size = 2 if kind == "bold" else 1
                        part = part[size:-size]
                    if kind:
                        preview.insert_with_tags_by_name(preview.get_end_iter(), part, kind)
                    else:
                        preview.insert(preview.get_end_iter(), part)
            for match in INLINE.finditer(line):
                kind = "code" if match[0].startswith("`") else "bold" if match[0].startswith("**") else "italic"
                self.buf.apply_tag_by_name(kind, self.buf.get_iter_at_offset(offset + match.start()),
                                           self.buf.get_iter_at_offset(offset + match.end()))
            offset += len(line) + 1
        if headings != getattr(self, "headings", None):
            empty(self.outline)
            self.headings = headings
            for index, marks, title in headings:
                btn = self.button("", lambda _, i=index: self.jump(i))
                btn.remove(btn.get_child())
                btn.add(clipped(marks + "   " + title, 21))
                btn.set_tooltip_text(title)
                btn.set_name("item")
                self.outline.add(btn)
            if not headings:
                self.outline.add(Gtk.Label(label="Use H1 or H2 to add\nsections to your outline.", xalign=0, name="caption"))
            self.outline.show_all()
        return False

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
        if event.keyval == Gdk.KEY_F11:
            self.toggle_fullscreen()
            return True
        if event.keyval == Gdk.KEY_Escape and self.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
            self.unfullscreen()
            return True
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if event.keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self.set_zoom(self.zoom + 10)
                return True
            if event.keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                self.set_zoom(self.zoom - 10)
                return True
            if event.keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self.set_zoom(100)
                return True
            if event.keyval == Gdk.KEY_D and event.state & Gdk.ModifierType.SHIFT_MASK:
                if self.editor.get_editable():
                    self.dictate()
                return True
            if event.keyval == Gdk.KEY_w and len(self.opened) > 1:
                self.close_tab(self.path)
                return True
            if event.keyval == Gdk.KEY_f:
                self.find.grab_focus()
                return True
            if event.keyval == Gdk.KEY_s:
                if self.scratch_pending:
                    GLib.source_remove(self.scratch_pending)
                self.save_scratch()
                self.flush()
                return True
            if event.keyval == Gdk.KEY_n and not self.proc:
                self.new_draft()
                return True
        return False

    def mark_dates(self, *_):
        year, month, _ = self.calendar.get_date()
        self.calendar.clear_marks()
        for key in self.events:
            if key.startswith(f"{year:04}-{month+1:02}-") and 1 <= int(key[-2:]) <= 31:
                self.calendar.mark_day(int(key[-2:]))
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

    def open_day(self, day, key=None):
        if self.proc or not self.flush():
            return
        self.select_key(day, key or str(day))
        self.choose()

    def select_key(self, day, key):
        self.loading = True
        self.day = day
        self.calendar.select_month(day.month-1, day.year)
        self.calendar.select_day(day.day)
        self.show_agenda()
        self.mark_dates()
        self.drafts.remove_all()
        self.drafts.append(str(day), "Daily note")
        for file in sorted(NOTES.glob(f"{day}-*.txt")):
            self.drafts.append(file.stem, "Draft " + file.stem[11:])
        if key not in (row[1] for row in self.drafts.get_model()):
            self.drafts.append(key, "Draft " + key[11:])
        self.drafts.set_active_id(key)
        self.loading = False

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
            if self.path:
                self.select_key(dt.date.fromisoformat(self.path.name[:10]), self.path.stem)
                self.navigation()
            else:
                self.editor.set_editable(False)
                self.record.set_sensitive(False)
                self.tools.set_sensitive(False)
            self.status.set_text("Cannot read that draft. Current note retained.")
            return
        self.editor.set_editable(True)
        self.record.set_sensitive(True)
        self.tools.set_sensitive(True)
        self.saved = text
        self.path = path
        self.loading = True
        try:
            mode = self.mode_path().read_text().strip()
        except (OSError, UnicodeError):
            mode = "md" if re.search(r"(?m)^#{1,6}\s+\S", text) else "text"
        self.format.set_active_id("md" if mode == "md" else "text")
        self.change_format()
        if GtkSource:
            self.buf.begin_not_undoable_action()
        self.buf.set_text(text)
        if GtkSource:
            self.buf.end_not_undoable_action()
        self.buf.place_cursor(self.buf.get_end_iter())
        self.edit_scroll.get_vadjustment().set_value(0)
        self.loading = False
        self.navigation()
        self.render()
        self.cursor()
        self.status.set_text("✓  Saved locally" if path.exists() else "Type or dictate. Drafts save automatically.")
        if self.views["Preview"].get_active() and not text:
            self.views["Edit"].set_active(True)
        self.editor.grab_focus()

    def changed(self, *_):
        start, end = self.buf.get_bounds()
        text = self.buf.get_text(start, end, True)
        self.count.set_text(f"{len(text.split()):,} words   ·   {len(text):,} chars   ·   {self.buf.get_line_count()} lines")
        if self.render_timer:
            GLib.source_remove(self.render_timer)
        self.render_timer = GLib.timeout_add(160, self.render)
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
                self.change_format()
                self.loading = True
                self.drafts.append(backup.stem, "Recovered " + backup.stem[-8:])
                self.drafts.set_active_id(backup.stem)
                self.loading = False
                self.navigation()
                self.status.set_text("File changed elsewhere. Saved your edits as a new draft.")
            else:
                write_note(self.path, text)
                if not self.proc:
                    self.status.set_text("✓  Saved locally")
        except (OSError, UnicodeError):
            self.status.set_text("Save failed. Check the folder and free space before closing.")
            return False
        if not self.mode_path().exists():
            try:
                write_note(self.mode_path(), self.format.get_active_id())
            except OSError:
                self.status.set_text("Note saved. Could not save its display mode.")
        self.saved = text
        self.dirty = False
        self.mark_dates()
        return True

    def busy(self, mode):
        self.mode = mode
        for widget in [self.calendar, self.drafts, self.new, self.today, self.tabs, self.notes]:
            widget.set_sensitive(not mode)
        self.record.set_sensitive(mode in ("", "record"))
        self.record.set_label("Stop & insert" if mode == "record" else "Talk")
        self.read.set_sensitive(not mode)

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

    def launch_voice(self, command, **options):
        try:
            child = sp.Popen([sys.executable, *map(str, command)], **options)
        except OSError:
            self.status.set_text("Unable to launch voice tools.")
            return

        def finished():
            if child.poll() is None:
                return True
            if child.returncode and self.get_realized():
                self.status.set_text("Voice tool exited. Check the voice setup in Accessibility.")
            return False

        GLib.timeout_add(400, finished)

    def talk(self, *_):
        if self.mode == "record":
            self.dictate()
            return
        if self.proc:
            return
        view = self.scratch if self.get_focus() == self.scratch else self.editor
        if view == self.editor and self.views["Preview"].get_active():
            self.views["Edit"].set_active(True)
        if not view.get_editable():
            return
        view.grab_focus()
        buf = view.get_buffer()
        if buf.get_has_selection():
            self.status.set_text("Place the cursor where you want to insert dictation.")
            return
        window = self.get_window()
        if not hasattr(window, "get_xid"):
            self.status.set_text("Start+V needs X11. Ctrl+Shift+D records directly into the note.")
            return
        self.status.set_text("Start+V   ·   Review your words before inserting.")
        self.launch_voice([HERE / "voice_overlay.py", "overlay", "--active-window", window.get_xid()])

    def speak(self, *_):
        if self.proc:
            return
        view = self.get_focus()
        if view not in (self.scratch, self.preview):
            view = self.preview if self.views["Preview"].get_active() else self.editor
        buf = view.get_buffer()
        text = buf.get_text(*(buf.get_selection_bounds() or buf.get_bounds()), True)
        if not text.strip():
            self.status.set_text("Type or dictate a note first.")
            return
        player = Path.home() / ".local/share/linuxutilities/reader/scripts/voice_player.py"
        if not player.is_file():
            player = HERE / "voice_player.py"
        # A private inherited descriptor avoids overwriting the clipboard or leaving a copy on disk.
        try:
            with tempfile.TemporaryFile() as source:
                source.write(text.encode("utf8"))
                if source.tell() > 2_000_000:
                    self.status.set_text("Select a shorter passage for the reader (under 2 MB).")
                    return
                source.flush()
                fd = source.fileno()
                self.status.set_text("Voice reader   ·   Choose the voice and press Space to play.")
                self.launch_voice([player, f"/proc/self/fd/{fd}"], pass_fds=(fd,))
        except OSError:
            self.status.set_text("Could not prepare the text for the reader.")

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
        self.busy("")
        self.editor.grab_focus()
        return False

    def close_request(self, *_):
        if self.mode == "record":
            self.dictate()
            return True
        if self.proc:
            self.status.set_text("Wait for transcription before closing.")
            return True
        if self.scratch_pending:
            GLib.source_remove(self.scratch_pending)
        self.save_scratch()
        self.save_layout()
        return not self.flush() or self.scratch_dirty


class DayNotes(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.antshiv.LinuxUtilities.DayNotes",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)

        for name in ("talk", "read"):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new("u"))
            action.connect("activate", self.voice_action)
            self.add_action(action)

    def voice_action(self, action, parameter):
        win = self.get_active_window()
        if win and win.is_active() and hasattr(win.get_window(), "get_xid") and win.get_window().get_xid() == parameter.get_uint32():
            if action.get_name() == "talk":
                win.talk()
            else:
                win.speak()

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
