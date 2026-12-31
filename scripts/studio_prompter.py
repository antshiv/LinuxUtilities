#!/usr/bin/python3
"""Transparent script reader and editor for a separate Elgato Prompter display."""

import gi, json, os, sys, time, cairo
from pathlib import Path
from bisect import bisect_right

gi.require_version("PangoCairo", "1.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, Pango, PangoCairo, GLib, Gio

path = (
    Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
    / "studio/prompter.json"
)


class Reader(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="com.antshiv.StudioPrompter",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.panel = None
        self.playing = False
        self.pending = 0
        self.pos = 0
        self.layout = None

    def target(self):
        d = Gdk.Display.get_default()
        monitors = [d.get_monitor(i) for i in range(d.get_n_monitors())]
        for m in monitors:
            g = m.get_geometry()
            if not (m.get_model() or "").startswith("DVI-I-") or (
                g.width,
                g.height,
            ) != (1024, 600):
                continue
            if any(
                g.intersect(n.get_geometry())[0]
                for n in monitors
                if n.get_model() != m.get_model()
            ):
                continue
            return g
        return None

    def build(self, hidden=False):
        self.geometry = None
        self.checkpoint = time.monotonic()
        state = json.loads(path.read_text()) if path.exists() else {}
        self.was_visible = state.get("reader_visible", False)
        self.panel = Gtk.ApplicationWindow(
            application=self, title="LinuxUtilities • Prompter"
        )
        self.panel.set_default_size(680, 690)
        self.panel.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.panel.connect("delete-event", lambda *_: self.close())
        self.panel.connect("key-press-event", self.key)
        self.screen = Gtk.Window(
            type=Gtk.WindowType.POPUP, title="Studio Prompter Output"
        )
        self.screen.set_accept_focus(False)
        self.screen.set_keep_above(True)
        self.rgba = self.screen.get_screen().get_rgba_visual()
        if self.rgba:
            self.screen.set_visual(self.rgba)
        self.screen.set_app_paintable(True)
        self.screen.set_default_size(1024, 600)
        self.screen.connect("draw", self.paint)
        self.screen.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.SCROLL_MASK
        )
        self.screen.connect("button-press-event", lambda *_: self.action("play"))
        self.screen.connect("scroll-event", self.scroll)
        self.screen.get_screen().connect("monitors-changed", self.changed)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        self.panel.add(box)
        row = Gtk.Box(spacing=8)
        box.pack_start(row, False, False, 0)
        self.play = Gtk.Button(label="Play")
        self.play.get_style_context().add_class("suggested-action")
        for b, act in [(self.play, "play"), (Gtk.Button(label="Reset"), "reset")]:
            b.connect("clicked", lambda _, a=act: self.action(a))
            row.pack_start(b, False, False, 0)
        self.mirror = Gtk.CheckButton(label="Mirror text")
        self.mirror.set_active(state.get("mirror", False))
        self.mirror.connect("toggled", self.update)
        row.pack_start(self.mirror, False, False, 4)
        self.off = Gtk.Button(label="Show reader")
        self.off.connect("clicked", lambda *_: self.toggle())
        row.pack_end(self.off, False, False, 0)
        arrange = Gtk.Button(label="ARandR")
        arrange.connect("clicked", lambda *_: GLib.spawn_command_line_async("arandr"))
        row.pack_end(arrange, False, False, 0)
        self.preview = Gtk.DrawingArea()
        self.preview.set_size_request(-1, 178)
        self.preview.connect("draw", self.paint)
        self.preview.add_tick_callback(self.tick)
        box.add(self.preview)
        book = Gtk.Notebook()
        box.pack_start(book, True, True, 0)
        tab = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=8)
        book.append_page(tab, Gtk.Label(label="Script"))
        files = Gtk.Box(spacing=8)
        for text, save in [("Open text…", False), ("Save as…", True)]:
            b = Gtk.Button(label=text)
            b.connect("clicked", lambda _, flag=save: self.file(flag))
            files.add(b)
        tab.add(files)
        self.controls(book, state)
        edit = Gtk.TextView(
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=14,
            right_margin=14,
            top_margin=12,
            bottom_margin=12,
        )
        self.style = Gtk.CssProvider()
        edit.get_style_context().add_provider(
            self.style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.editor_font()
        self.buf = edit.get_buffer()
        self.buf.set_text(
            state.get(
                "text",
                "Welcome to Antshiv Robotics.\n\nPaste your script in the editor and press Play.\n\nUse the center pedal to pause or resume. The left and right pedals adjust your reading speed.",
            )
        )
        self.buf.connect("changed", self.update)
        sc = Gtk.ScrolledWindow()
        sc.set_shadow_type(Gtk.ShadowType.IN)
        sc.add(edit)
        tab.pack_start(sc, True, True, 0)
        for label, attr, low, high, default in [
            ("Speed (px/s)", "speed", 10, 220, 54),
            ("Text size", "size", 24, 100, 54),
        ]:
            line = Gtk.Box(spacing=12)
            line.add(Gtk.Label(label=label, width_chars=12, xalign=0))
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
            scale.set_value_pos(Gtk.PositionType.RIGHT)
            scale.set_value(state.get(attr, default))
            scale.connect("value-changed", self.update)
            setattr(self, attr, scale)
            line.pack_start(scale, True, True, 0)
            box.pack_start(line, False, False, 0)
        self.note = Gtk.Label(
            label="Ctrl + Enter   Play / pause      •      Esc   Show desktop      •      Saved locally",
            xalign=0,
        )
        box.add(self.note)
        self.pos = state.get("position", 0)
        self.last = time.monotonic()
        self.screen.add_tick_callback(self.tick)
        self.bridge = Gio.SimpleAction.new_stateful(
            "studio", GLib.VariantType.new("(ss)"), self.snapshot()
        )
        self.bridge.connect("activate", self.configure)
        self.add_action(self.bridge)
        self.panel.get_child().show_all()
        if not hidden:
            self.panel.present()
        edit.grab_focus()
        return True

    def controls(self, book, state):
        self.settings = {}
        self.options = {}
        for title, fields in [
            (
                "Appearance",
                [
                    ("Font", "font", "Sans Semi-Bold 16", None),
                    ("Alignment", "align", "Left", ["Left", "Center", "Right"]),
                    ("Line spacing", "spacing", 15, (0, 80)),
                    ("Side margins", "margin", 60, (0, 300)),
                    ("Vertical margins", "padding", 12, (0, 200)),
                    ("Editor font size", "editor", 16, (11, 34)),
                ],
            ),
            (
                "Color & opacity",
                [
                    ("Text", "color", "#ffffff", None),
                    ("Text opacity %", "ink", 100, (0, 100)),
                    ("Output brightness %", "brightness", 100, (5, 100)),
                    ("Background", "background", "#000000", None),
                    ("Background opacity %", "alpha", 100, (0, 100)),
                    ("Click through to underlying windows", "passthrough", False, True),
                ],
            ),
            (
                "Guide & playback",
                [
                    (
                        "Reading guide",
                        "guide",
                        "Arrow",
                        ["Arrow", "Line", "Dot", "Off"],
                    ),
                    ("Guide color", "marker", "#4fd9be", None),
                    ("Eye line %", "height", 43, (5, 95)),
                    ("Guide size", "guide_size", 22, (5, 64)),
                    ("Guide opacity %", "guide_alpha", 100, (0, 100)),
                    ("Start delay (s)", "delay", 0, (0, 15)),
                    ("Loop script", "loop", False, True),
                ],
            ),
        ]:
            scroll = Gtk.ScrolledWindow()
            grid = Gtk.Grid(column_spacing=18, row_spacing=6, margin=12)
            scroll.add(grid)
            book.append_page(scroll, Gtk.Label(label=title))
            for i, (label, k, default, spec) in enumerate(fields):
                value = self.settings[k] = state.get(k, default)
                if spec is not True:
                    grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
                if spec is True:
                    w = Gtk.CheckButton(label=label, active=value)
                    w.connect(
                        "toggled", lambda b, name=k: self.setting(name, b.get_active())
                    )
                elif isinstance(spec, tuple):
                    w = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, *spec, 1)
                    w.set_value_pos(Gtk.PositionType.RIGHT)
                    w.set_value(value)
                    w.connect(
                        "value-changed",
                        lambda b, name=k: self.setting(name, int(b.get_value())),
                    )
                elif isinstance(spec, list):
                    w = Gtk.ComboBoxText()
                    for item in spec:
                        w.append_text(item)
                    w.set_active(spec.index(value))
                    w.connect(
                        "changed",
                        lambda b, name=k: self.setting(name, b.get_active_text()),
                    )
                elif k == "font":
                    w = Gtk.FontButton(font_name=value, show_size=False, use_font=True)
                    w.connect("font-set", lambda b: self.setting("font", b.get_font()))
                else:
                    rgba = Gdk.RGBA()
                    rgba.parse(value)
                    w = Gtk.ColorButton(rgba=rgba)
                    w.connect(
                        "color-set",
                        lambda b, name=k: self.setting(name, b.get_rgba().to_string()),
                    )
                self.options[k] = w
                w.set_hexpand(True)
                grid.attach(w, 0 if spec is True else 1, i, 2 if spec is True else 1, 1)

    def setting(self, k, v):
        self.settings[k] = v
        if k == "editor":
            self.editor_font()
        if k == "passthrough" and self.screen.get_visible():
            self.input_shape()
        self.update(None)

    def input_shape(self):
        region = cairo.Region()
        if not self.settings["passthrough"]:
            region.union(cairo.RectangleInt(0, 0, 1024, 600))
        self.screen.get_window().input_shape_combine_region(region, 0, 0)

    def editor_font(self):
        px = self.settings["editor"]
        self.style.load_from_data(f"textview {{font-size: {px}px;}}".encode())

    def file(self, save):
        dlg = Gtk.FileChooserDialog(
            title="Save script" if save else "Open script",
            transient_for=self.panel,
            action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "Save" if save else "Open",
            Gtk.ResponseType.OK,
        )
        if save:
            dlg.set_current_name("Script.txt")
            dlg.set_do_overwrite_confirmation(True)
        try:
            if dlg.run() == Gtk.ResponseType.OK:
                f = Path(dlg.get_filename())
                if save:
                    f.write_text(self.text())
                else:
                    text = f.read_text(encoding="utf-8-sig")
                    if "\0" in text:
                        raise ValueError("Choose a plain text file.")
                    self.buf.set_text(text)
        except (OSError, ValueError) as e:
            self.note.set_text(str(e))
        finally:
            dlg.destroy()

    def toggle(self):
        if self.screen.get_visible():
            self.pause()
            self.screen.hide()
            self.off.set_label("Show reader")
            self.save()
            return
        g = self.target()
        if not g:
            self.note.set_text(
                "Preview only. Extend the 1024 × 600 Prompter in ARandR."
            )
            self.panel.present()
            return
        self.geometry = (g.x, g.y, g.width, g.height)
        self.screen.move(g.x, g.y)
        self.screen.show_all()
        self.input_shape()
        self.off.set_label("Show desktop")
        self.save()
        if not self.screen.is_composited() or not self.rgba:
            self.note.set_text(
                "Transparency needs a running X11 compositor such as Picom."
            )

    def draw(self):
        self.screen.queue_draw()
        self.preview.queue_draw()

    def changed(self, *_):
        self.publish()
        g = self.target()
        if self.screen.get_visible() and (
            not g or self.geometry != (g.x, g.y, g.width, g.height)
        ):
            self.toggle()

    def text(self):
        return self.buf.get_text(*self.buf.get_bounds(), True)

    def values(self):
        data = dict(
            text=self.text(),
            size=self.size.get_value(),
            speed=self.speed.get_value(),
            mirror=self.mirror.get_active(),
            position=self.pos,
            reader_visible=self.screen.get_visible(),
        )
        data.update(self.settings)
        return data

    def snapshot(self):
        values = self.values()
        values.update(
            active=self.screen.get_visible(),
            playing=self.playing,
            attached=self.target() is not None,
            cue=self.cue(),
        )
        return GLib.Variant("a{ss}", {k: str(v) for k, v in values.items()})

    def publish(self):
        if hasattr(self, "bridge"):
            self.bridge.set_state(self.snapshot())

    def configure(self, action, arg):
        key, value = arg.unpack()
        if key == "command":
            if value == "play" and not self.screen.get_visible():
                self.toggle()
                if not self.screen.get_visible():
                    return
            self.action(value)
            return
        if key == "seek":
            try:
                self.seek(int(value))
            except ValueError:
                pass
            return
        if key == "text":
            self.buf.set_text(value)
        elif key in ("speed", "size"):
            getattr(self, key).set_value(float(value))
        elif key == "mirror":
            self.mirror.set_active(value == "True")
        elif key in self.options:
            widget = self.options[key]
            if isinstance(widget, Gtk.Scale):
                widget.set_value(float(value))
            elif isinstance(widget, Gtk.CheckButton):
                widget.set_active(value == "True")
            elif key == "font":
                widget.set_font(value)
                self.setting(key, value)
            elif isinstance(widget, Gtk.ColorButton):
                color = Gdk.RGBA()
                if color.parse(value):
                    widget.set_rgba(color)
                    self.setting(key, value)

    def save(self):
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0
        data = self.values()
        self.publish()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(path)
        return False

    def save_due(self):
        self.pending = 0
        return self.save()

    def update(self, widget):
        if widget == self.buf:
            self.pos = 0
            self.playing = False
            self.play.set_label("Play")
        line = self.cue() if self.layout and widget != self.buf else -1
        if line >= 0:
            old_bounds = self.bounds(line)
        self.layout = None
        if line >= 0:
            self.ensure_layout()
            # Keep progress within the current paragraph on reflow.
            old_top, old_end = old_bounds
            top, end = self.bounds(line)
            self.pos = top + (self.pos - old_top) * (end - top) / max(1, old_end - old_top)
        self.draw()
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(200, self.save_due)

    def close(self):
        self.save()
        self.panel.hide()
        return True

    def ensure_layout(self):
        if self.layout is not None:
            return
        v = self.settings
        margin = v["margin"]
        text = self.text()
        self.layout = self.screen.create_pango_layout(text)
        font = Pango.FontDescription(v["font"])
        font.set_absolute_size(self.size.get_value() * Pango.SCALE)
        self.layout.set_font_description(font)
        self.layout.set_width(int((1024 - 2 * margin) * Pango.SCALE))
        self.layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        self.layout.set_alignment(getattr(Pango.Alignment, v["align"].upper()))
        self.layout.set_spacing(int(v["spacing"] * Pango.SCALE))
        pad = v["padding"]
        y = max(pad + 5, min(600 - pad - 5, 6 * v["height"]))
        self.limit = max(1, self.layout.get_pixel_size()[1] + y - self.size.get_value() * 0.6 - pad)
        # Pango indices are UTF-8 bytes. Both editors address logical lines.
        self.cues = []
        offset = 0
        for line, paragraph in enumerate(text.split("\n")):
            if paragraph.strip():
                top = self.layout.index_to_pos(offset).y / Pango.SCALE
                self.cues.append((top, line))
            offset += len(paragraph.encode("utf-8")) + 1

    def cue(self):
        self.ensure_layout()
        if not self.cues:
            return -1
        index = bisect_right(self.cues, (self.pos, float("inf"))) - 1
        return self.cues[max(0, index)][1]

    def bounds(self, line):
        for i, (top, number) in enumerate(self.cues):
            if line == number:
                end = self.cues[i+1][0] if i+1 < len(self.cues) else self.layout.get_pixel_size()[1]
                return top, end

    def seek(self, line):
        self.ensure_layout()
        for top, number in self.cues:
            if number == line:
                self.pos = top
                self.draw()
                self.save()
                return

    def paint(self, widget, cr):
        v = self.settings
        cr.save()
        if widget == self.preview:
            w, h = widget.get_allocated_width(), widget.get_allocated_height()
            cr.set_source_rgb(0.06, 0.09, 0.13)
            cr.paint()
            scale = min(w / 1024, h / 600)
            cr.translate((w - 1024 * scale) / 2, (h - 600 * scale) / 2)
            cr.scale(scale, scale)
            cr.rectangle(0, 0, 1024, 600)
            cr.clip()
            cr.set_source_rgb(0.25, 0.35, 0.47)
            cr.paint()
            cr.set_source_rgb(0.38, 0.49, 0.6)
            for i in range(0, 1024, 80):
                for j in range(0, 600, 80):
                    cr.rectangle(i, j, 40, 40)
                    cr.rectangle(i + 40, j + 40, 40, 40)
            cr.fill()
        else:
            cr.set_operator(cairo.OPERATOR_SOURCE)

        def tint(k, a):
            rgb = Gdk.RGBA()
            rgb.parse(v[k])
            level = v["brightness"] / 100
            cr.set_source_rgba(
                rgb.red * level, rgb.green * level, rgb.blue * level, v[a] / 100
            )

        tint("background", "alpha")
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self.mirror.get_active():
            cr.translate(1024, 0)
            cr.scale(-1, 1)
        margin, pad = v["margin"], v["padding"]
        y = max(pad + 5, min(600 - pad - 5, 6 * v["height"]))
        self.ensure_layout()
        start = y - self.size.get_value() * 0.6
        self.pos = min(self.limit, self.pos)
        cr.rectangle(0, pad, 1024, 600 - 2 * pad)
        cr.clip()
        tint("color", "ink")
        cr.move_to(margin, start - self.pos)
        PangoCairo.show_layout(cr, self.layout)
        tint("marker", "guide_alpha")
        r = v["guide_size"] / 2
        if v["guide"] == "Arrow":
            cr.move_to(10, y - r)
            cr.line_to(10 + 2 * r, y)
            cr.line_to(10, y + r)
            cr.fill()
        elif v["guide"] == "Dot":
            cr.arc(10 + r, y, r, 0, 6.284)
            cr.fill()
        elif v["guide"] == "Line":
            cr.rectangle(0, y - r / 8, 1024, max(1, r / 4))
            cr.fill()
        if self.playing and self.start_at > time.monotonic():
            cr.set_source_rgba(0.04, 0.04, 0.06, 0.93)
            cr.paint()
            cr.set_source_rgb(1, 1, 1)
            cr.set_font_size(80)
            cr.move_to(486, 330)
            cr.show_text(str(int(self.start_at - time.monotonic()) + 1))
        cr.restore()
        return True

    def tick(self, widget, clock):
        if not self.playing or widget != (
            self.screen if self.screen.get_visible() else self.preview
        ):
            return True
        now = time.monotonic()
        previous = self.cue()
        if now >= self.start_at and self.layout:
            self.pos += min(0.12, max(0, now - self.last)) * self.speed.get_value()
            if self.pos >= self.limit:
                if self.settings["loop"]:
                    self.pos = 0
                else:
                    self.pause()
        if self.cue() != previous:
            self.publish()
        self.last = now
        if now - self.checkpoint >= 5:
            self.checkpoint = now
            self.save()
        self.draw()
        return True

    def scroll(self, _, event):
        self.pos = max(
            0, self.pos + (75 if event.direction == Gdk.ScrollDirection.DOWN else -75)
        )
        self.draw()
        self.publish()
        return True

    def key(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            if self.screen.get_visible():
                self.toggle()
            else:
                self.close()
            return True
        if (
            event.keyval == Gdk.KEY_Return
            and event.state & Gdk.ModifierType.CONTROL_MASK
        ):
            self.action("play")
            return True
        return False

    def pause(self):
        self.playing = False
        self.play.set_label("Play")
        self.draw()
        self.publish()

    def action(self, a):
        if a == "toggle":
            self.toggle()
        elif a == "edit":
            self.panel.present()
        elif a == "play":
            if self.playing:
                self.pause()
                self.save()
            else:
                if self.layout and self.pos >= self.limit:
                    self.pos = 0
                self.last = time.monotonic()
                self.start_at = self.last + self.settings["delay"]
                self.playing = True
                self.play.set_label("Pause")
                self.publish()
        elif a == "reset":
            self.pause()
            self.pos = 0
            self.draw()
            self.save()
        elif a == "mirror":
            self.mirror.set_active(not self.mirror.get_active())
        elif a in ("slower", "faster"):
            self.speed.set_value(self.speed.get_value() + (8 if a == "faster" else -8))
        elif a == "focus":
            if self.panel.is_visible() and self.screen.get_visible():
                self.panel.hide()
            else:
                self.panel.present()

    def do_command_line(self, cmd):
        args = cmd.get_arguments()
        a = args[1] if len(args) > 1 else "toggle"
        if a == "status":
            cmd.print_literal(
                json.dumps(
                    dict(
                        active=bool(self.panel and self.screen.get_visible()),
                        playing=self.playing,
                        position=self.pos,
                    )
                )
                + "\n"
            )
            return 0
        if not self.panel:
            if a not in ("toggle", "focus", "play", "edit", "connect"):
                return 0
            if not self.build(hidden=a in ("connect", "toggle", "play")):
                return 1
            if a in ("connect", "edit", "focus") and self.was_visible and self.target():
                self.toggle()
            if a == "focus":
                return 0
        if (
            a == "play"
            and not self.screen.get_visible()
            and not self.panel.is_visible()
        ):
            self.toggle()
            if not self.screen.get_visible():
                return 0
        self.action(a)
        return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(Reader().run(sys.argv))
