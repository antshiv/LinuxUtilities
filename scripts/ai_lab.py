#!/usr/bin/python3
"""LinuxUtilities Personal AI Lab. Local data review and command training."""

import fcntl
import json
import os
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
import ai_lab_data as data
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, Gio

HERE = Path(__file__).resolve().parent
CSS = b"""
window, .base {background:#0b1321;color:#eaf2ff}
* {font-family: "DejaVu Sans";font-size:15px;color:#e6efff}
.title {font-size:26px;font-weight:800}
.head {font-size:20px;font-weight:bold}
.note {color:#a6b9d2;font-size:14px}
.tag {color:#73e6cb;font-size:13px;letter-spacing:1.3px;font-weight:bold}
.card {background:linear-gradient(145deg,#1b2c46,#111b2d 60%,#181e38);border:1px solid #2a3b54;border-radius:16px;padding:20px}
.banner {background:linear-gradient(115deg,#10374a,#16284d 42%,#302558 84%,#22213f);border:1px solid #36516e;border-radius:17px;padding:17px 22px;border-color:#425d86;box-shadow:0 4px 14px alpha(#000,0.23)}
button,entry,combobox button {background:#1d3049;border:1px solid #324966;box-shadow:none;text-shadow:none;border-radius:9px;padding:9px 12px}
button:hover {background:#284766}
button:checked {background:linear-gradient(115deg,#155461,#303471);border-color:#59daca;box-shadow:inset 0 1px alpha(#92fbff,.25)}
button:checked label {color:#8df4de}
button.primary {background:linear-gradient(115deg,#64f2ca,#74d9ff);border-color:#75edd9;box-shadow:0 2px 9px alpha(#38dcc8,.15)}
button.primary label {color:#102333;font-weight:bold}
button.primary:hover {background:linear-gradient(110deg,#a1ffeb,#a2e7ff)}
button:disabled label {color:#72859e}
button.primary:disabled {background:#31435a;border-color:#364864;box-shadow:none}
entry,textview,textview text {background:#0a1424;caret-color:#88fce4}
textview text {font-size:17px}
textview text selection,entry selection {background:#315f8a}
scrolledwindow {border-radius:10px;border:1px solid #304360;background:#0a1424}
list,row,menu,menuitem,popover,dialog box {background:#142237}
messagedialog.background, messagedialog .dialog-vbox, messagedialog .message-area, messagedialog .message-area label {background:#142237;color:#eaf2ff}
row:selected,menuitem:hover {background:#2c4861}
progressbar trough {min-width:100px;background:#0b1528;min-height:6px;border:none}
progressbar progress {background:linear-gradient(90deg,#46d1c8,#93ffe1);min-height:6px;border:none}
.matrix {background:linear-gradient(125deg,#192c42,#101c30 55%,#221e3c);border:1px solid #354b62;border-top:3px solid #ed8678;border-radius:12px;padding:16px 20px;border-top-color:#8c99ff}
.before .tag {color:#ffae9b}
.before {border-top:3px solid #e28479;background:linear-gradient(145deg,#342539,#141f32 52%)}
.after {border-top:3px solid #6ae6ce;background:linear-gradient(145deg,#15353d,#131f31 55%)}
.matrix separator {background:#334357;min-height:1px}
.matrix button {padding:5px 12px}
.matrix .column {color:#98aec7;font-size:13px;letter-spacing:1px;font-weight:bold}
.goal {font-weight:bold}
.badge,.count {color:#79e4ca;font-weight:bold}
.badge {background:#173b40;padding:7px 12px;border-radius:14px}
.summary {background:linear-gradient(105deg,#102939,#1c2345);border-radius:10px;padding:9px 14px;border:1px solid #304660}
.matrix .tag {color:#94cfff}
.memory progress {background:linear-gradient(90deg,#796bff,#d1a3ff)}
.disk progress {background:linear-gradient(90deg,#46a1ff,#84ebff)}
.base,.shell, .shell viewport {background:#0b1019;border:none;border-radius:0}
.rail {background:#101723;padding:14px 12px;border-right:1px solid #273446}
.inspect {background:#101723;padding:14px;border-left:1px solid #273446}
.rail button,.studio button,.inspect button,.studio entry {background:#131c29;box-shadow:none;border-color:#304055;padding:5px 8px;border-radius:6px}
.rail button {background:transparent;border-color:transparent}
.rail button:hover,.studio button:hover,.inspect button:hover {background:#243649;border-color:#51708e}
.rail button.active {background:linear-gradient(110deg,#20364a,#192537);border-color:#29425a}
.rail button.active label {color:#8ff6ff}
.rail label,.studio label,.inspect label,.studio entry {font-size:14px}
.rail .group,.studio .group,.inspect .group {color:#9fb3cc;font-size:12px;letter-spacing:1px}
.rail .brand,.studio .brand,.inspect .brand {font-size:16px;font-weight:bold}
.studio .hero {font-size:23px;font-weight:bold}
.studio .metric,.inspect .metric {font-size:19px;font-weight:bold}
.studio .small,.studio button label,.inspect .small,.rail .small {font-size:13px}
.studio .small,.inspect .small,.rail .small {color:#a7bbd1}
.tile,.runtime {background:linear-gradient(130deg,#192334,#131b29);border:1px solid #2b3a4f;border-radius:10px;padding:12px}
.runtime {background:linear-gradient(110deg,#152a37,#151e31 57%,#221d3d)}
.tile separator,.runtime separator,.inspect separator {background:#2b384a;min-height:1px}
.studio .badge {color:#77e9bc;font-size:13px;padding:4px 9px}
.studio .badge.missing {background:#402e27;color:#ffc898}
.studio button.primary {background:linear-gradient(125deg,#224253,#282949);border-color:#4f6986}
.studio button.primary label {color:#d2faff}
.studio button.primary:hover {background:#345479}
.footer {padding:6px 12px;background:#101723;border-top:1px solid #263447}
.footer label {font-size:13px}
.footer button {padding:4px 8px}
.studio paned separator {min-width:9px;background:#101926}
.studio textview text {font-size:15px}
.stat {background:linear-gradient(120deg,#1a2a41,#1b2034);border-radius:9px;border:1px solid #30425a;padding:9px}
.studio .stat label.small {font-size:12px}
.studio .stat label.metric {font-size:17px}
.studio .node {background:#212d44;border:1px solid #435173;border-radius:12px;min-width:22px;min-height:22px;font-size:12px}
.studio .node.complete {background:linear-gradient(130deg,#357dd9,#6154d6);color:white;border-color:#798eff}
.studio .node.active {background:#423b8b;border-color:#8c9bff;box-shadow:0 0 8px #514fbd}
.studio .connector {min-height:2px;background:#465c92}
.studio .good {color:#72eccb}
.studio .worse {color:#ffac92}
.studio .active {color:#71f3ef;font-weight:bold}
.studio .value {font-size:13px}
.studio .collection {padding:8px 11px;border-left-width:3px}
.studio .collection button {padding:2px 7px}
.studio .collection .badge {padding:3px 8px}
.studio .collection.intent {background:linear-gradient(110deg,#103342,#131f2f);border-left-color:#46d8ed}
.studio .collection.dictation {background:linear-gradient(110deg,#142a4a,#131e2d);border-left-color:#599aff}
.studio .collection.ocr {background:linear-gradient(110deg,#282044,#191b30);border-left-color:#b590ff}
.studio .collection.voice {background:linear-gradient(110deg,#113433,#12212c);border-left-color:#3fdfad}
.studio .collection.intent image,.studio .collection.intent .badge {color:#68eaff;background:#153847}
.studio .collection.dictation image,.studio .collection.dictation .badge {color:#90baff;background:#1c3351}
.studio .collection.ocr image,.studio .collection.ocr .badge {color:#d3bfff;background:#352952}
.studio .collection.selected {border-color:#65d9ea}
.studio .collection .open {background:transparent;border-color:transparent}
.studio .collection .open:hover {background:#26374d}
.studio .empty-preview {background:linear-gradient(110deg,#101a29,#101624);padding:9px}
.studio button.launch {background:linear-gradient(115deg,#345da9,#6947c0);border-color:#848bff}
.studio button.launch:disabled {background:#1d2b42;border-color:#435269}
.studio button.launch:disabled label {color:#93a4bc}
.training progress {background:linear-gradient(90deg,#32cfd9,#7160ff,#bd94ff)}
.studio button.mic {background:linear-gradient(110deg,#793048,#bd4d49);border-color:#e08784}
.studio button.mic.live {background:#c73542;box-shadow:0 0 12px alpha(#ff6e65,.56)}
.studio .runtime textview text {font-size:19px;background:#17253c}
.studio .runtime textview {background:#17253c}
.studio treeview.view {background:#111d2e;color:#e0edff}
.studio treeview.view:selected {background:#23475b;color:#adffed}
.studio treeview.view header button {background:#1b2d44;border-radius:0}
.studio treeview.view header button label {color:#afc8e3;font-size:13px}
.studio button:checked {background:#1e4257;border-color:#40cfd5}
.studio .matched {background:linear-gradient(125deg,#143741,#183144);border-color:#39cdda;box-shadow:inset 0 0 10px alpha(#2cc5cd,.16)}
.studio .before {background:#342435}
.studio .after {background:#143339}
.separator {background:#354866}
"""


# Artwork is rendered locally once per widget. No animation or polling.
ART = {
    "library": ("#8ecaff", "#6257f5", "M2 6h8l2 3h10v11H2z M6 13h11 M6 16h7"),
    "dictation": (
        "#63eaff",
        "#2673ed",
        "M3 12v2 M7 8v9 M11 4v16 M15 7v10 M19 10v5 M23 11v2",
    ),
    "rules": (
        "#67ffce",
        "#10988b",
        "M12 7Q7 4 2 5v14q5-1 10 2 5-3 10-2V5q-5-1-10 2v14 M6 10l2 .5 M16 10.5l2 -.5",
    ),
    "ocr": (
        "#ffce76",
        "#ed7042",
        "M3 8V4h5 M16 4h5v4 M3 16v4h5 M16 20h5v-4 M8 9h8 M12 9v7 M10 16h4",
    ),
    "voice": (
        "#dfafff",
        "#8551f6",
        "M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v4 M9 22h6",
    ),
    "intent": ("#ff9cc8", "#cb4588", "M3 5h18v14H3z M7 9l3 3-3 3 M13 15h4"),
}


def svg_image(body, width, height):
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">{body}</svg>'.encode()
    )
    loader.close()
    return Gtk.Image.new_from_pixbuf(loader.get_pixbuf())


def emblem(key):
    light, deep, path = ART[key]
    return svg_image(
        f"""
    <linearGradient id="g" x2="95%" y2="100%">
    <stop stop-color="{light}" stop-opacity=".42"/>
    <stop offset="1" stop-color="{deep}" stop-opacity=".18"/></linearGradient>
    <rect x="1" y="1" width="34" height="34" rx="10" fill="url(#g)" stroke="{light}" stroke-opacity=".5"/>
    <path transform="translate(6 6)" d="{path}" stroke="{light}" stroke-width="1.8"
          stroke-linecap="round" stroke-linejoin="round" fill="none"/>""",
        36,
        36,
    )


def illustration(key):
    """Decorative miniatures, separate from live telemetry."""
    light, deep, _ = ART[key]
    base = f"""<linearGradient id="ink" x2="1" y2=".4"><stop stop-color="{light}"/><stop offset="1" stop-color="{deep}"/></linearGradient>
    <rect x="1" y="1" width="60" height="56" rx="7" fill="#101b2b" stroke="#2c4059"/>"""
    if key == "voice":
        art = "".join(
            f'<rect x="{5 + i * 2.6}" y="{29 - h / 2}" width="1.6" height="{h}" fill="url(#ink)"/>'
            for i, h in enumerate(
                (3, 8, 16, 9, 24, 38, 27, 15, 8, 22, 33, 19, 8, 13, 27, 18, 7, 11, 5, 3)
            )
        )
    elif key == "dictation":
        art = """<path d="M5 39L12 34 16 37 21 15 26 42 31 35 35 38 41 11 45 40 51 32 57 35" fill="none" stroke="url(#ink)" stroke-width="2"/>
        <path d="M5 29L12 31 18 27 24 30 28 22 34 34 41 31 46 19 51 36 57 28" fill="none" stroke="#a78bfa"/>"""
    elif key == "ocr":
        art = """<rect x="13" y="7" width="36" height="44" rx="3" fill="#cadbe8"/>
        <path d="M19 14h17M19 18h23M19 26h23M19 31h23M19 36h18M19 44h23" stroke="#507190" stroke-width="2"/>
        <rect x="10" y="22" width="42" height="18" rx="2" fill="#1fd6e3" fill-opacity=".25" stroke="#20bacb"/>"""
    elif key == "library":
        art = "".join(
            f'<rect x="{x}" y="{y}" width="21" height="19" rx="3" fill="{c}"/><path d="M{x} {y + 16}l7 -9 5 5 4 -4 5 8z" fill="#18283c"/>'
            for x, y, c in [
                (8, 8, "#89b4cc"),
                (33, 8, "#97d4c3"),
                (8, 31, "#f7bf88"),
                (33, 31, "#9a97e8"),
            ]
        )
    elif key == "intent":
        art = """<path d="M10 16l6 5-6 5 M21 26h14" stroke="#fea0cd" stroke-width="2" fill="none"/><path d="M10 36h40 M10 42h26" stroke="#586b8c" stroke-width="3"/>"""
    else:
        art = "".join(
            f'<rect x="10" y="{11 + i * 10}" width="{w}" height="4" rx="2" fill="url(#ink)"/><circle cx="51" cy="{13 + i * 10}" r="2" fill="#829bae"/>'
            for i, w in enumerate((32, 21, 27, 15))
        )
    return svg_image(base + art, 62, 58)


def aurora():
    body = """<linearGradient id="silk">
    <stop stop-color="#21fadd" stop-opacity="0"/>
    <stop offset=".18" stop-color="#30ffe1"/>
    <stop offset=".45" stop-color="#5cdcff"/>
    <stop offset=".7" stop-color="#ab7bff"/>
    <stop offset=".85" stop-color="#ff93dc"/>
    <stop offset="1" stop-color="#bc81ff" stop-opacity="0"/>
    </linearGradient>"""
    for x, y, color in [(46, 29, "#00fde1"), (96, 42, "#428cff"), (138, 29, "#cd63ff")]:
        body += f'<radialGradient id="c{x}"><stop stop-color="{color}" stop-opacity=".45"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient><ellipse cx="{x}" cy="{y}" rx="45" ry="29" fill="url(#c{x})"/>'
    for i in range(29):
        t = i / 28
        curve = f"M0 38 C38 {46 - 60 * t} 44 {69 - 61 * t} 83 {28 + 18 * t} S126 {6 + 54 * t} 180 29"
        body += f'<path d="{curve}" stroke="url(#silk)" fill="none" stroke-width=".9" opacity="{0.24 + 0.65 * t**4}"/>'
    for x, y in [(29, 14), (47, 52), (76, 12), (102, 22), (140, 16), (154, 47)]:
        body += f'<circle cx="{x}" cy="{y}" r="1.15" fill="#d1f9ff"/>'
    return svg_image(body, 180, 66)


def box(vertical=False, gap=12, style=None):
    w = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL
        if vertical
        else Gtk.Orientation.HORIZONTAL,
        spacing=gap,
    )
    if style:
        w.get_style_context().add_class(style)
    return w


def put(parent, child, grow=False):
    parent.pack_start(child, grow, grow, 0)
    return child


def label(parent, text, style=None, grow=False, wrap=False):
    w = Gtk.Label(label=text, xalign=0)
    if style:
        w.get_style_context().add_class(style)
    if wrap:
        w.set_line_wrap(True)
        w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        w.set_max_width_chars(38)
    return put(parent, w, grow)


def entry(parent, placeholder):
    w = Gtk.Entry()
    w.set_placeholder_text(placeholder)
    return put(parent, w)


def editor(parent, writable=True, height=95):
    sc = put(parent, Gtk.ScrolledWindow(), True)
    sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sc.set_min_content_height(height)
    view = Gtk.TextView(
        wrap_mode=Gtk.WrapMode.WORD_CHAR, editable=writable, cursor_visible=writable
    )
    view.set_left_margin(14)
    view.set_right_margin(14)
    view.set_top_margin(12)
    view.set_bottom_margin(12)
    view.set_pixels_below_lines(4)
    sc.add(view)
    return view.get_buffer()


def read(buf):
    return buf.get_text(*buf.get_bounds(), True).strip()


def combo(parent, names=()):
    widget = put(parent, Gtk.ComboBoxText())
    for name in names:
        widget.append_text(name)
    if names:
        widget.set_active(0)
    return widget


class Lab(Gtk.Window):
    def __init__(self):
        super().__init__(title="Personal AI Lab · LinuxUtilities")
        self.set_default_size(1310, 704)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.tmp = tempfile.TemporaryDirectory(prefix="lu-lab-")
        self.work = Path(self.tmp.name)
        self.playing = self.recorder = self.previous = None
        self.busy = False
        self.css = Gtk.CssProvider()
        self.zoom = 0
        self.zoom_file = data.ROOT / "zoom"
        try:
            self.zoom = int(self.zoom_file.read_text())
        except (ValueError, OSError):
            pass
        self.resize_text(0)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.css, 600
        )
        root = box(False, 0, "base")
        self.add(root)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.nav = {}
        self.compute = None
        self.ocr_activity = ""
        self.skip_demo = False
        self.inspector_before_compute = True
        self.sidebar = put(
            root, self.scroll(self.navigation(), 210 + max(0, self.zoom) * 12)
        )
        center = put(root, box(True, 0), True)
        put(center, self.stack, True)
        self.inspector = put(
            root, self.scroll(self.monitor(), 244 + max(0, self.zoom) * 7)
        )
        bottom = put(center, box(False, 10, "footer"))
        self.status = label(
            bottom,
            "Local storage   ·   Original files stay unchanged",
            "note",
            True,
            True,
        )
        self.status.set_width_chars(12)
        self.focus_state = None
        self.button(bottom, "Home", lambda: self.jump_surface("--home"))
        self.button(bottom, "Models", lambda: self.open_compute("engines"))
        self.button(bottom, "Compute", lambda: self.open_compute("compute"))
        self.button(bottom, "Workspace", lambda: self.jump_surface("center"))
        self.button(
            bottom,
            "Menu",
            lambda: self.sidebar.set_visible(not self.sidebar.get_visible()),
        )
        self.button(bottom, "Focus", self.toggle_focus)
        self.button(
            bottom,
            "Inspector",
            lambda: self.inspector.set_visible(not self.inspector.get_visible()),
        )
        for title, build in [
            ("Overview", self.dashboard),
            ("Activity", self.activity),
            ("Experiments", self.overview),
            ("Dictation", self.dictation),
            ("Vocabulary", self.dictionary),
            ("OCR images", self.images),
            ("My voice", self.voice),
            ("Train", self.training),
            ("Library", self.datasets),
        ]:
            page = box(False, 15)
            viewport = Gtk.ScrolledWindow()
            viewport.set_min_content_height(250)
            viewport.get_style_context().add_class("shell")
            viewport.add(page)
            self.stack.add_titled(viewport, title, title)
            build(page)
        self.compute_slot = Gtk.ScrolledWindow()
        self.compute_slot.set_min_content_height(300)
        self.stack.add_named(self.compute_slot, "Compute")
        self.switched()
        self.stack.connect("notify::visible-child-name", self.switched)
        self.connect("delete-event", self.close_lab)

        self.sample()
        GLib.timeout_add_seconds(2, self.sample)

    def resize_text(self, step):
        self.zoom = max(-2, min(6, self.zoom + step))
        if step:
            self.zoom_file.write_text(str(self.zoom))
        css = re.sub(
            rb"size:(\d+)px",
            lambda m: f"size:{int(m[1]) + self.zoom}px".encode(),
            CSS,
        )
        for key, (light, deep, _) in ART.items():
            css += f""".matrix button.{key} {{background:linear-gradient(115deg,alpha({light},.18),alpha({deep},.18));border-color:alpha({light},.4)}}
            .matrix button.{key} label {{color:{light}}}
            .matrix button.{key}:hover {{background:alpha({deep},.45);border-color:{light}}}""".encode()
        self.css.load_from_data(css)
        if hasattr(self, "sidebar"):
            self.sidebar.set_size_request(210 + max(0, self.zoom) * 12, -1)
            self.inspector.set_size_request(244 + max(0, self.zoom) * 7, -1)

    def sample(self):
        try:
            self.previous, values = data.resources(self.previous)
        except OSError:
            return True
        if values[0] is not None:
            self.history = (self.history + [values[0]])[-30:]
            self.chart.queue_draw()
        for i, ((value, bar), v) in enumerate(zip(self.meters, values)):
            value.set_text(
                "…" if v is None else (f"{v:.1f} GiB" if i == 2 else f"{v:.0f}%")
            )
            bar.set_fraction(
                min(
                    1,
                    (v or 0)
                    / (shutil.disk_usage(Path.home()).total / 2**30 if i == 2 else 100),
                )
            )
        return True

    def open_compute(self, page):
        import compute_nodes

        if self.compute is None:
            try:
                profile = compute_nodes.profile()
            except (OSError, ValueError, KeyError, sp.SubprocessError):
                profile = None
            self.compute = compute_nodes.gui(
                profile, engines=page == "engines", parent=self
            )
            self.compute_slot.add(self.compute)
            self.compute_slot.show_all()
            self.compute.pages.connect(
                "notify::visible-child-name", self.compute_changed
            )
        self.compute.pages.set_visible_child_name(page)
        self.stack.set_visible_child_name("Compute")
        self.compute_changed()

    def compute_changed(self, *_):
        if not self.compute or self.stack.get_visible_child_name() != "Compute":
            return
        selected = (
            "Models"
            if self.compute.pages.get_visible_child_name() == "engines"
            else "Compute"
        )
        for key in ("Models", "Compute"):
            style = self.nav[key].get_style_context()
            (style.add_class if key == selected else style.remove_class)("active")
        self.status.set_text(
            "Model catalog" if selected == "Models" else "Compute & network"
        )

    def navigate(self, name):
        if name in ("Models", "Compute"):
            self.open_compute("engines" if name == "Models" else "compute")
        else:
            self.stack.set_visible_child_name(name)

    def open_ocr_catalog(self):
        self.open_compute("engines")
        self.compute.pages.get_child_by_name("engines").show_ocr()

    def switched(self, *_):
        self.stop_play()
        if self.recorder:
            self.safe(self.finish_capture)
        name = self.stack.get_visible_child_name() or "Overview"
        if name == "Compute":
            self.inspector_before_compute = self.inspector.get_visible()
            self.inspector.hide()
        elif getattr(self, "last_surface", None) == "Compute":
            self.inspector.set_visible(self.inspector_before_compute)
        self.last_surface = name
        self.context.set_text(self.nav[name].get_label())
        for key, card in self.media_panels.items():
            if name == key:
                card.set_no_show_all(False)
                card.show_all()
                card.set_no_show_all(True)
                self.safe(self.media_counts)
            else:
                card.hide()
        if name == "OCR images" and not self.busy:
            self.update_ocr_picker()
            if self.ocr_activity and self.image:
                self.status.set_text(
                    "Review extracted text here. Press Copy to use it elsewhere."
                )
        if name == "OCR images" and not self.image and not self.skip_demo:
            self.safe(self.demo_invoice)
        if name == "Train":
            self.training_info.set_no_show_all(False)
            self.training_info.show_all()
            self.training_info.set_no_show_all(True)
            self.safe(self.update_training_info)
        else:
            self.training_info.hide()
        if name == "Dictation":
            self.clip_details.set_no_show_all(False)
            self.clip_details.show_all()
            self.clip_details.set_no_show_all(True)
            self.safe(self.suggestions)
        else:
            self.clip_details.hide()
        for key, btn in self.nav.items():
            style = btn.get_style_context()
            (style.add_class if key == name else style.remove_class)("active")
        if name in ("Overview", "Activity", "Experiments"):
            self.safe(self.refresh_overview)
        if name == "Library":
            self.safe(self.refresh_library)
            self.dataset_panel.set_no_show_all(False)
            self.dataset_panel.show_all()
            self.dataset_panel.set_no_show_all(True)
            if (
                self.datasets_ui.mapped_source is None
                and self.datasets_ui.provider.get_visible_child_name()
                == "Personal datasets"
            ):
                self.safe(lambda: self.datasets_ui.local(self.datasets_ui.kind))
            self.safe(self.datasets_ui.update)
        else:
            self.dataset_panel.hide()

    def safe(self, fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - surface local task errors in the UI
            self.status.set_text(str(exc)[:250])

    def button(self, parent, text, fn, primary=False):
        w = Gtk.Button(label=text)
        if primary:
            w.get_style_context().add_class("primary")
        w.connect("clicked", lambda *_: self.safe(fn))
        return put(parent, w)

    def background(self, fn, done, message, on_error=None):
        if self.busy:
            raise ValueError("Another local task is running. Wait for it to finish.")
        self.task.set_text("Processing…")
        self.busy = True
        self.status.set_text(message)

        def finished(value, error):
            self.task.set_text("Ready")
            self.busy = False
            if error:
                if on_error:
                    self.safe(on_error)
                self.status.set_text(error[:240])
            else:
                self.safe(lambda: done(value))
            return False

        def run():
            try:
                GLib.idle_add(finished, fn(), None)
            except Exception as exc:  # noqa: BLE001 - surface local task errors in the UI
                GLib.idle_add(finished, None, str(exc))

        threading.Thread(target=run, daemon=True).start()

    def card(self, page, tag, title, hint, icon=None):
        w = put(page, box(True, 12, "card"), True)
        header = put(w, box(False, 10))
        if icon:
            put(header, emblem(icon))
        label(header, tag, "tag")
        label(w, title, "head")
        label(w, hint, "note", wrap=True)
        return w

    def chooser(self, title, patterns):
        dialog = Gtk.FileChooserNative.new(
            title, self, Gtk.FileChooserAction.OPEN, "Open", "Cancel"
        )
        f = Gtk.FileFilter()
        f.set_name(title)
        for pattern in patterns:
            f.add_pattern(pattern)
        dialog.add_filter(f)
        path = (
            dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        )
        dialog.destroy()
        return Path(path) if path else None

    def stop_play(self):
        if hasattr(self, "player"):
            self.player.stop()
        if hasattr(self, "voice_player"):
            self.voice_player.stop()
            self.synthesis.stop()
        if self.playing and self.playing.poll() is None:
            self.playing.terminate()
        self.playing = None

    def play(self, path):
        if not path or not path.is_file():
            raise ValueError("Choose a recording first.")
        if self.recorder:
            raise ValueError("Stop recording before playback.")
        self.stop_play()
        self.playing = sp.Popen(["pw-play", str(path)])

    def audio_buttons(self, row, path):
        self.button(row, "▶  Play", lambda: self.play(path()))
        self.button(row, "Stop", self.stop_play)

    def scroll(self, child, width):
        viewport = Gtk.ScrolledWindow()
        viewport.set_size_request(width, -1)
        viewport.get_style_context().add_class("shell")
        viewport.add(child)
        return viewport

    def navigation(self):
        rail = box(True, 5, "rail")
        top = put(rail, box(False, 7))
        put(
            top,
            svg_image(
                '<linearGradient id="g" x2="1" y2="1"><stop stop-color="#21d6df"/><stop offset="1" stop-color="#9054ed"/></linearGradient><rect width="34" height="34" rx="9" fill="url(#g)"/><path d="M11 12l-5 5 5 5 M23 12l5 5-5 5 M20 8l-6 18" fill="none" stroke="white" stroke-width="2"/>',
                34,
                34,
            ),
        )
        brand = put(top, box(True, 2))
        label(brand, "LinuxUtilities", "brand")
        label(brand, "Personal AI Studio", "small")
        for category, links in [
            (
                "OVERVIEW",
                [
                    ("Overview", "Dashboard", "view-grid-symbolic"),
                    ("Models", "Model catalog", "applications-science-symbolic"),
                    ("Compute", "Compute", "network-server-symbolic"),
                    ("Activity", "Activity", "document-open-recent-symbolic"),
                ],
            ),
            (
                "PERSONALIZE",
                [
                    (
                        "Dictation",
                        "Speech recognition",
                        "audio-input-microphone-symbolic",
                    ),
                    ("Vocabulary", "Dictionary", "accessories-dictionary-symbolic"),
                    ("My voice", "My voice", "audio-volume-high-symbolic"),
                    ("OCR images", "OCR & documents", "image-x-generic-symbolic"),
                ],
            ),
            (
                "TRAINING",
                [
                    ("Train", "Training Studio", "utilities-terminal-symbolic"),
                    ("Library", "Datasets", "folder-symbolic"),
                    ("Experiments", "Experiments", "view-list-symbolic"),
                ],
            ),
        ]:
            label(rail, category, "group").set_margin_top(13)
            for name, title, icon in links:
                btn = self.button(
                    rail,
                    title,
                    lambda dest=name: self.navigate(dest),
                )
                btn.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
                btn.set_always_show_image(True)
                btn.get_image().set_margin_end(6)
                btn.get_child().set_halign(Gtk.Align.START)
                self.nav[name] = btn
        label(rail, "SYSTEM", "group").set_margin_top(13)
        self.button(
            rail, "Open data folder", lambda: sp.Popen(["xdg-open", str(data.ROOT)])
        )
        zoom = put(rail, box(False, 5))
        zoom.set_homogeneous(True)
        for title, step in [("A−", -1), ("Reset", 0), ("A+", 1)]:
            self.button(zoom, title, lambda n=step: self.resize_text(n or -self.zoom))
        return rail

    def monitor(self):
        panel = box(True, 14, "inspect")
        label(panel, "AI Inspector", "brand")
        label(panel, "Local system  /  Live", "small")
        context = put(panel, box(True, 7, "tile"))
        label(context, "Active workspace", "goal")
        self.context = label(context, "Dashboard", "note", wrap=True)
        self.task = label(context, "Ready", "small", wrap=True)
        self.clip_details = put(panel, box(True, 6, "tile"))
        self.clip_details.set_no_show_all(True)
        label(self.clip_details, "Audio source", "goal")
        self.media_panels = {}
        for name, title in [
            ("My voice", "Audio quality"),
            ("OCR images", "Extraction"),
        ]:
            card = put(panel, box(True, 6, "tile"))
            label(card, title, "goal")
            card.set_no_show_all(True)
            self.media_panels[name] = card
        self.dataset_panel = put(panel, box(True, 6, "tile"))
        self.dataset_panel.set_no_show_all(True)
        self.training_info = put(panel, box(True, 7, "tile"))
        self.training_info.set_no_show_all(True)
        performance = put(panel, box(True, 8, "tile"))
        label(performance, "Live performance", "goal")
        self.meters = []
        for name, style in [
            ("CPU usage", "cpu"),
            ("System memory", "memory"),
            ("Home disk free", "disk"),
        ]:
            label(performance, name, "small")
            value = label(performance, "…", "metric")
            bar = put(performance, Gtk.ProgressBar())
            bar.get_style_context().add_class(style)
            self.meters.append((value, bar))
        label(performance, f"{os.cpu_count()} logical CPUs", "small")
        local = put(panel, box(True, 7, "tile"))
        label(local, "Last evaluation", "goal")
        self.result = label(local, "", "small", wrap=True)
        self.result.set_max_width_chars(19)
        self.button(
            local, "Train and test", lambda: self.stack.set_visible_child_name("Train")
        )
        label(panel, "CPU history   /   60 s", "small")
        self.history = []
        self.chart = put(panel, Gtk.DrawingArea())
        self.chart.set_size_request(150, 42)
        self.chart.connect("draw", self.draw_history)
        return panel

    def draw_history(self, widget, cr):
        width, height = widget.get_allocated_width() / 30, widget.get_allocated_height()
        for i, value in enumerate(self.history):
            cr.set_source_rgb(0.28 + i / 90, 0.84 - i / 100, 0.95)
            size = max(2, height * value / 100)
            cr.rectangle(i * width, height - size, width * 0.68, size)
            cr.fill()

    def route(self, key):
        if key in data.KINDS:
            self.collection.set_active(data.KINDS.index(key))
            self.datasets_ui.go("Library")
            key = "Library"
        self.stack.set_visible_child_name(key)

    def dashboard(self, page):
        body = put(page, box(True, 10, "studio"), True)
        body.set_border_width(14)
        label(body, "Dashboard    /    Overview", "small")
        row = put(body, box(False, 8))
        heading = put(row, box(True, 2), True)
        label(heading, "Your Personal AI", "hero")
        label(heading, "Teach your computer how you work.", "small")
        search = put(row, Gtk.SearchEntry())
        search.set_placeholder_text("Search tools…")
        search.set_valign(Gtk.Align.CENTER)
        self.button(row, "Refresh", self.refresh_overview, True).set_valign(
            Gtk.Align.CENTER
        )
        hero = put(body, box(True, 7, "runtime"))
        line = put(hero, box(False, 8))
        details = put(line, box(True, 7), True)
        label(details, "C-Kernel-Engine   /   Local runtime", "brand")
        stats = put(details, box(False, 10))
        self.runtime = label(stats, "", "badge")
        self.stats = label(stats, "", "small")
        put(line, aurora())
        put(hero, Gtk.Separator())
        self.dataset_info = label(hero, "", "small")
        self.tiles = []
        self.tile_counts = {}
        self.grid = put(
            body, Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        )
        for key, title, desc, first, target, second, other in [
            (
                "dictation",
                "Speech recognition",
                "Start + V recordings",
                "Review",
                "Dictation",
                "Samples",
                "dictation",
            ),
            (
                "rules",
                "Personal dictionary",
                "Custom vocabulary",
                "Edit terms",
                "Vocabulary",
                "Dictation",
                "Dictation",
            ),
            (
                "voice",
                "My voice",
                "Record or import WAV",
                "Record",
                "My voice",
                "Samples",
                "voice",
            ),
            (
                "ocr",
                "OCR & documents",
                "Read local images",
                "Open OCR",
                "OCR images",
                "Pairs",
                "ocr",
            ),
            (
                "library",
                "Dataset library",
                "Review and export",
                "Browse",
                "Library",
                "Activity",
                "Activity",
            ),
            (
                "intent",
                "Desktop commands",
                "Local CKE classifier",
                "Train",
                "Train",
                "Examples",
                "intent",
            ),
        ]:
            tile = box(True, 7, "tile")
            line = put(tile, box(False, 5), True)
            text = put(line, box(True, 5), True)
            label(text, title, "goal").set_line_wrap(True)
            label(text, desc, "small").set_line_wrap(True)
            self.tile_counts[key] = label(text, "", "small")
            put(line, illustration(key))
            put(tile, Gtk.Separator())
            actions = put(tile, box(False, 5))
            actions.set_homogeneous(True)
            for caption, name in [(first, target), (second, other)]:
                self.button(
                    actions, caption, lambda dest=name: self.route(dest)
                ).set_hexpand(True)
            self.tiles.append(
                (tile, f"{title} {desc} {first} {second} {key}".casefold())
            )
        self.empty = label(
            body, "No matching tools. Clear the search to see all six.", "note"
        )
        self.empty.set_no_show_all(True)
        self.layout_key = None

        def arrange(*_):
            query = search.get_text().strip().casefold()
            cols = max(
                1,
                min(
                    3,
                    (self.grid.get_allocated_width() + 12)
                    // (236 + max(0, self.zoom) * 13),
                ),
            )
            if self.layout_key == (query, cols):
                return
            self.layout_key = query, cols
            for child in self.grid.get_children():
                self.grid.remove(child)
            visible = [w for w, words in self.tiles if query in words]
            for i, w in enumerate(visible):
                self.grid.attach(w, i % cols, i // cols, 1, 1)
                w.show_all()
            self.empty.set_visible(not visible)

        search.connect("search-changed", arrange)
        self.grid.connect("size-allocate", lambda *_: GLib.idle_add(arrange))
        arrange()
        self.recent = put(body, box(True, 7, "tile"))
        label(self.recent, "Recent activity", "goal")
        self.events = put(self.recent, box(True, 6))

    def activity(self, page):
        panel = put(page, box(True, 12, "card"), True)
        label(panel, "Local activity", "title")
        label(panel, "Approved samples and the latest command evaluation", "note")
        self.timeline = put(panel, box(True, 12))

    def refresh_overview(self):
        self.runtime.set_text(
            "●  Library found" if self.has_engine else "CKE unavailable"
        )
        if not self.has_engine:
            self.runtime.get_style_context().add_class("missing")
        rows = [row for kind in data.KINDS for row in data.examples(kind)]
        self.stats.set_text(f"Approved samples: {len(rows)}")
        self.dataset_info.set_text(
            f"Recordings saved: {len(data.recordings())}   ·   Local storage   ·   Command training only"
        )
        names = {
            "dictation": "Transcript",
            "ocr": "Image pair",
            "intent": "Command",
            "voice": "Voice sample",
        }
        history = [(r["approved"], names[r["kind"]] + " approved") for r in rows]
        for kind in names:
            self.tile_counts[kind].set_text(
                f"{sum(r['kind'] == kind for r in rows)} approved"
            )
        self.tile_counts["rules"].set_text(f"Rules active: {len(data.vocabulary())}")
        self.tile_counts["library"].set_text(f"Examples: {len(rows)}")
        report = data.ROOT / "intent-result.txt"
        if report.exists():
            history.append((report.stat().st_mtime, "Command evaluation completed"))
        for panel, limit in [(self.events, 3), (self.timeline, 100)]:
            for w in panel.get_children():
                w.destroy()
            for when, what in sorted(history, reverse=True)[:limit]:
                row = put(panel, box())
                label(row, what, "small", True)
                label(row, time.strftime("%d %b  %H:%M", time.localtime(when)), "small")
            if not history:
                label(
                    panel,
                    "Approved samples and command evaluations will appear here.",
                    "small",
                    wrap=True,
                )
            panel.show_all()
        self.refresh_matrix()

    def overview(self, page):
        panel = put(page, box(True, 10, "matrix"), True)
        head = put(panel, box())
        heading = put(head, box(True, 4), True)
        label(heading, "01    /    LOCAL EXPERIMENTS", "tag")
        label(heading, "Which experiment fits my machine?", "title")
        self.engine_state = label(head, "", "badge")
        self.button(head, "Refresh", lambda: self.refresh_overview())
        grid = Gtk.Grid(column_spacing=18, row_spacing=5)
        put(panel, grid, True)

        def cell(text, col, row, style=None):
            w = Gtk.Label(label=text, xalign=0)
            w.set_hexpand(col in (0, 1, 2))
            if style:
                w.get_style_context().add_class(style)
            grid.attach(w, col, row, 1, 1)
            return w

        for col, name in enumerate(
            ("GOAL", "INPUT", "WHAT YOU CAN CHECK", "SAVED", "WORKSPACE")
        ):
            cell(name, col, 0, "column")
        self.counts = {}
        for i, (goal, source, check, key, destination) in enumerate(
            [
                (
                    "Correct speech",
                    "Start + V recording",
                    "Transcript changes",
                    "dictation",
                    "Dictation",
                ),
                (
                    "Teach a name",
                    "Misheard phrase",
                    "Future word replacements",
                    "rules",
                    "Vocabulary",
                ),
                (
                    "Read a document",
                    "PNG or JPEG",
                    "Extracted text",
                    "ocr",
                    "OCR images",
                ),
                (
                    "Collect speech",
                    "Microphone or WAV",
                    "Audio and script pairs",
                    "voice",
                    "My voice",
                ),
                (
                    "Train commands",
                    "Labeled phrases",
                    "18 held-out predictions",
                    "intent",
                    "Train",
                ),
            ],
            1,
        ):
            divider = Gtk.Separator()
            grid.attach(divider, 0, 2 * i - 1, 5, 1)
            row = box(False, 10)
            row.set_hexpand(True)
            put(row, emblem(key))
            label(row, goal, "goal")
            grid.attach(row, 0, 2 * i, 1, 1)
            cell(source, 1, 2 * i, "note")
            cell(check, 2, 2 * i)
            self.counts[key] = cell("", 3, 2 * i, "count")
            button = Gtk.Button(label=destination + "   →")
            button.get_style_context().add_class(key)
            button.connect(
                "clicked",
                lambda _, name=destination: self.stack.set_visible_child_name(name),
            )
            grid.attach(button, 4, 2 * i, 1, 1)
        foot = put(panel, box(False, 12, "summary"))
        self.verdict = label(foot, "", "note", True, True)
        self.button(
            foot,
            "Open library",
            lambda: self.stack.set_visible_child_name("Library"),
            True,
        )

    def refresh_matrix(self):
        self.engine_state.set_text(
            "●  CKE library found" if self.has_engine else "CKE training unavailable"
        )
        for key, w in self.counts.items():
            count = (
                len(data.vocabulary()) if key == "rules" else len(data.examples(key))
            )
            w.set_text(str(count))
        report = data.ROOT / "intent-result.txt"
        match = (
            re.search(r"(\d+/\d+) held-out written phrases correct", report.read_text())
            if report.exists()
            else None
        )
        self.result.set_text(
            f"{match[1]} correct on held-out phrases" if match else "No evaluation yet"
        )
        if match:
            self.verdict.set_text(
                f"Last command test    ·    {match[1]} correct    ·    Written phrases only."
            )
        else:
            self.verdict.set_text(
                "Only desktop commands train here. Speech and image reviews prepare local datasets."
            )

    def compare(self, *_):
        if self.pending_diff:
            GLib.source_remove(self.pending_diff)
        self.pending_diff = GLib.timeout_add(160, self.highlight)

    def highlight(self):
        self.pending_diff = None
        self.replacements = {}
        texts = []
        for buf in (self.raw, self.ref):
            start, end = buf.get_bounds()
            buf.remove_tag_by_name("difference", start, end)
            texts.append(buf.get_text(start, end, True))
        if not texts[0]:
            self.safe(self.suggestions)
            self.edits.set_text("No source text")
            return False
        if max(map(len, texts)) > 30000:
            self.safe(self.suggestions)
            self.edits.set_text("Large transcript   ·   highlighting paused")
            return False
        changes = data.changed_spans(*texts)
        for pair in changes:
            original, corrected = pair
            if original and corrected:
                self.replacements[original] = texts[1][slice(*corrected)]
            for buf, span in zip((self.raw, self.ref), pair):
                if span:
                    buf.apply_tag_by_name(
                        "difference", *(buf.get_iter_at_offset(pos) for pos in span)
                    )
        self.safe(self.suggestions)
        n = len(changes)
        self.edits.set_text(
            f"{n} changed passage" + ("" if n == 1 else "s") if n else "Words match"
        )
        return False

    def jump_surface(self, *args):
        if self.recorder:
            self.finish_capture()
        self.stop_play()
        sp.Popen([str(HERE.parent / "linuxutilities"), *args])
        self.iconify()

    def toggle_focus(self):
        if self.focus_state is None:
            self.focus_state = (
                self.sidebar.get_visible(),
                self.inspector.get_visible(),
            )
            self.sidebar.hide()
            self.inspector.hide()
        else:
            a, b = self.focus_state
            self.sidebar.set_visible(a)
            self.inspector.set_visible(b)
            self.focus_state = None

    def suggestions(self):
        for child in self.pairs.get_children():
            child.destroy()
        vocab = {a.lower(): b for a, b in data.vocabulary().items()}
        for (a, b), correct in self.replacements.items():
            heard = self.raw.get_text(
                self.raw.get_iter_at_offset(a), self.raw.get_iter_at_offset(b), True
            )
            if max(len(heard), len(correct)) > 96 or "\n" in heard + correct:
                continue
            row = put(self.pairs, box(False, 8))
            for phrase in [heard, correct]:
                name = label(row, phrase, "note", True)
                name.set_width_chars(16)
                name.set_ellipsize(Pango.EllipsizeMode.END)
                name.set_tooltip_text(phrase)
            if vocab.get(heard.lower()) == correct:
                label(row, "✓ Active", "tag")
            else:
                self.button(
                    row, "Review rule", lambda x=heard, y=correct: self.propose(x, y)
                )
        if not self.pairs.get_children():
            label(
                self.pairs,
                "Edit the transcript above to see suggested replacements.",
                "note",
                wrap=True,
            )
        self.pairs.show_all()

    def propose(self, heard, correct):
        self.heard.set_text(heard)
        self.wanted.set_text(correct)
        self.stack.set_visible_child_name("Vocabulary")
        self.wanted.grab_focus()

    def dictation(self, page):
        from speech_review import Review

        body = put(page, box(True, 9, "studio"), True)
        body.set_border_width(12)
        panel = put(body, box(True, 4, "runtime"))
        bar = put(panel, box(False, 8))
        label(bar, "Speech recognition", "brand")
        self.notes = combo(bar)
        self.notes.set_hexpand(True)
        self.summary = label(bar, "", "small")
        self.player = put(panel, Review(self.status))
        self.note = None
        self.pending_diff = None
        self.replacements = {}
        editors = put(body, Gtk.Paned(), True)
        left = box(True, 6, "tile")
        right = box(True, 6, "tile")
        editors.pack1(left, True, True)
        editors.pack2(right, True, True)
        label(left, "What the computer heard", "goal")
        label(right, "What I actually said", "goal")
        self.raw = editor(left, False)
        self.ref = editor(right)
        self.raw.create_tag("difference", background="#653821", foreground="#ffe2b8")
        self.ref.create_tag("difference", background="#154b40", foreground="#97f8d1")
        for buf in (self.raw, self.ref):
            buf.connect("changed", self.compare)
        rules = put(body, box(True, 5, "tile"))
        self.expander = put(rules, Gtk.Expander(label="Vocabulary improvements"))
        self.expander.set_expanded(True)
        self.pairs = box(True, 3)
        self.expander.add(self.pairs)
        self.edits = label(rules, "", "small")
        self.clip_info = label(self.clip_details, "", "small", wrap=True)
        self.clip_info.set_max_width_chars(18)
        drafts = {}

        def select(*_):
            self.stop_play()
            if self.note:
                drafts[self.note] = read(self.ref)
            self.note = None
            self.clip_info.set_text(self.player.load(None))
            self.raw.set_text("")
            self.ref.set_text("")
            i = self.notes.get_active()
            if i < 0:
                return
            path = self.paths[i]
            raw = path.with_name("transcript.raw.txt")
            original = (raw if raw.is_file() else path).read_text().strip()
            corrected = path.read_text().strip()
            self.note = path.with_name("recording.wav")
            self.raw.set_text(original)
            self.ref.set_text(drafts.get(self.note, corrected))
            self.clip_info.set_text(
                path.parent.name + "\n" + self.player.load(self.note)
            )

        def refresh():
            self.paths = data.recordings()
            self.summary.set_text(f"{len(data.examples('dictation'))} approved")
            self.notes.remove_all()
            self.note = None
            self.clip_info.set_text(self.player.load(None))
            self.raw.set_text("")
            self.ref.set_text("")
            for p in self.paths:
                self.notes.append_text(
                    time.strftime(
                        "%d %b %Y   ·   %H:%M:%S", time.localtime(p.stat().st_mtime)
                    )
                )
            if self.paths:
                self.notes.set_active(0)
            else:
                self.clip_info.set_text("No saved Start + V recordings yet.")

        self.notes.connect("changed", lambda *_: self.safe(select))
        self.safe(refresh)
        self.button(bar, "Refresh", refresh)

        def rule():
            selection = self.raw.get_selection_bounds()
            if not selection:
                raise ValueError(
                    "Highlight the misheard words in the left panel first."
                )
            self.heard.set_text(self.raw.get_text(*selection, True))
            if self.pending_diff:
                GLib.source_remove(self.pending_diff)
                self.highlight()
            bounds = tuple(it.get_offset() for it in selection)
            self.wanted.set_text(self.replacements.get(bounds, ""))
            self.stack.set_visible_child_name("Vocabulary")
            self.wanted.grab_focus()

        row = put(body, box(False, 7))
        self.button(
            row,
            "Show both",
            lambda: editors.set_position(editors.get_allocated_width() // 2),
        )
        self.button(row, "Editor only", lambda: editors.set_position(0))
        self.button(row, "New word rule", rule)
        self.button(
            row,
            "Approve transcript",
            lambda: self.save("dictation", self.note, read(self.raw), read(self.ref)),
            True,
        )

    def save(self, kind, source, original, text, metadata=None):
        if kind != "intent" and not source:
            raise ValueError("Choose a sample first.")
        data.approve(kind, source, original, text, metadata)
        if kind in ("ocr", "voice"):
            self.media_counts()
        if kind == "dictation":
            self.summary.set_text(f"{len(data.examples(kind))} approved")
        self.status.set_text(
            "Approved locally. Open Library to inspect, remove or export this example."
        )

    def dictionary(self, page):
        left = self.card(
            page,
            "START + V   /   PERSONAL",
            "Correct a recurring name",
            "These rules affect future final dictation. Use specific phrases so ordinary words keep their meaning.",
            icon="rules",
        )
        label(left, "Sounds like  ·  what ASR typed", "note")
        self.heard = entry(left, "e.g. sea kernel engine")
        label(left, "Write as", "note")
        self.wanted = entry(left, "C-Kernel-Engine")
        right = self.card(
            page,
            "DICTIONARY",
            "Active word rules",
            "Select a rule to inspect or remove it. Original recordings are never rewritten.",
        )
        self.rules = combo(right)

        def refresh():
            self.rules.remove_all()
            for key, value in sorted(data.vocabulary().items()):
                self.rules.append(key, key[:24] + "   →   " + value[:24])
            self.rules.set_active(0)

        def approve():
            data.change_term(self.heard.get_text(), self.wanted.get_text())
            refresh()
            self.heard.set_text("")
            self.wanted.set_text("")
            self.status.set_text(
                "Rule active for future Start + V dictation. No model training was needed."
            )

        self.button(left, "Approve word rule", approve, True)
        label(left, "Check ambiguous names with Tab before sending.", "note", wrap=True)

        def fill(a, b):
            self.heard.set_text(a)
            self.wanted.set_text(b)

        def suggestions():
            label(right, "Try a correction   ·   approval required", "note")
            for a, b in [
                ("B3", "P3"),
                ("Horizon", "Ryzen"),
                ("Sea Kernel", "C-Kernel-Engine"),
                ("Get Hub", "GitHub"),
            ]:
                if a in ("B3", "Sea Kernel"):
                    row = put(right, box(False, 6))
                self.button(row, f"{a}   →   {b}", lambda x=a, y=b: fill(x, y))

        def remove():
            data.change_term(self.rules.get_active_id() or "")
            refresh()
            self.status.set_text("Removed vocabulary rule.")

        def inspect():
            key = self.rules.get_active_id()
            if key:
                self.heard.set_text(key)
                self.wanted.set_text(data.vocabulary()[key])

        actions = put(right, box())
        self.button(actions, "Inspect rule", inspect)
        self.button(actions, "Remove selected rule", remove)
        suggestions()
        self.safe(refresh)

    def images(self, page):
        import studio_media as media
        import screen_ocr
        import model_runner

        body = put(page, box(True, 10, "studio"), True)
        body.set_border_width(14)
        heading = put(body, box())
        label(heading, "OCR & Document Studio", "hero", True)
        self.document_count = label(heading, "", "badge")
        model_bar = put(body, box(False, 8))
        label(model_bar, "OCR MODEL", "tag")
        picker = put(model_bar, Gtk.ComboBoxText())
        self.ocr_picker = picker
        models = {
            "tesseract": ("Tesseract", "Local · word boxes"),
            "qwen-vl": ("Qwen3-VL 8B", "GGUF · Q4_K_M + Q8_0"),
            "indra": ("Indra Tiny", "ONNX · text only"),
        }
        detail = label(model_bar, "", "small", True, True)
        self.ocr_badge = label(model_bar, "Ready", "badge")

        def update_picker(prefer=None):
            selected = prefer or picker.get_active_id()
            picker.remove_all()
            available = []
            for key, ready in (
                ("tesseract", media.tesseract()[0]),
                ("qwen-vl", screen_ocr.qwen_available()),
                ("indra", model_runner.verified("indra")),
            ):
                if ready:
                    available.append(key)
                    picker.append(key, models[key][0])
            if available:
                picker.set_active_id(
                    selected if selected in available else available[0]
                )
            else:
                detail.set_text("No OCR installed. Open Model catalog.")
            picker.set_sensitive(bool(available))

        def changed(*_):
            key = picker.get_active_id()
            if key:
                detail.set_text(models[key][1])
                self.ocr_badge.set_text(
                    self.ocr_activity.split(" · ", 1)[1]
                    if self.ocr_activity.startswith(models[key][0] + " · ")
                    else "Ready"
                )

        picker.connect("changed", changed)
        self.update_ocr_picker = update_picker
        update_picker()
        self.button(model_bar, "Catalog", lambda: self.open_ocr_catalog())
        tools = put(body, box(False, 6))
        imports = put(tools, box(False, 6))
        actions = put(tools, box(False, 6))
        split = put(body, Gtk.Paned(), True)
        left = box(True, 8, "tile")
        right = box(True, 8, "tile")
        split.pack1(left, True, False)
        split.pack2(right, True, False)
        preview_heading = label(left, "Document preview", "goal")
        controls = put(left, box(False, 5))
        sc = put(left, Gtk.ScrolledWindow(), True)
        sc.set_min_content_width(230)
        sc.set_min_content_height(230)
        canvas = Gtk.DrawingArea()
        sc.add(canvas)
        self.image = None
        self.extracted = ""
        self.ocr_boxes = []
        pix = None
        demo = False
        baseline = None
        suggestions = {}
        zoom = 1
        result_header = put(right, box(False, 5))
        label(result_header, "Extracted text", "goal", True)

        def copy_result():
            value = read(text)
            if not value:
                raise ValueError("Read text first. Clipboard unchanged.")
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(value, -1)
            clipboard.store()
            self.status.set_text("Copied to clipboard. Paste with Ctrl+V.")

        self.button(result_header, "Copy", copy_result)
        category = combo(
            right, ["Document", "Invoice", "Receipt", "Technical notes", "Screenshot"]
        )
        text = editor(right)
        self.ocr_text = text
        fields = Gtk.Grid(column_spacing=8, row_spacing=6, column_homogeneous=True)
        field_panel = put(right, Gtk.Expander(label="Invoice fields"))
        field_panel.set_no_show_all(True)
        field_panel.add(fields)
        inputs = {}
        for i, key in enumerate(media.invoice("")):
            cell = box(True, 2)
            fields.attach(cell, i % 2, i // 2, 1, 1)
            label(cell, key, "small")
            w = entry(cell, key)
            w.set_width_chars(10)
            w.connect("notify::has-focus", lambda *_: canvas.queue_draw())
            inputs[key] = w
        fields.set_no_show_all(True)

        def show_fields(*_):
            if category.get_active() in (1, 2):
                field_panel.show()
                fields.set_no_show_all(False)
                fields.show_all()
                fields.set_no_show_all(True)
                for key, value in media.invoice(read(text)).items():
                    if not inputs[key].get_text():
                        inputs[key].set_text(value)
            else:
                field_panel.hide()
                fields.hide()

        category.connect("changed", show_fields)
        notice = label(
            right, "Open a document or capture a screenshot.", "small", wrap=True
        )
        self.document_info = label(
            self.media_panels["OCR images"], "Local extraction", "small", wrap=True
        )
        self.document_info.set_max_width_chars(19)

        def draw(widget, cr):
            w, h = widget.get_allocated_width(), widget.get_allocated_height()
            if not pix:
                cr.set_source_rgb(0.58, 0.7, 0.82)
                cr.set_font_size(15)
                cr.move_to(max(10, w / 2 - 78), h / 2)
                cr.show_text("PDF   /   PNG   /   JPEG")
                return
            scale = min(w / pix.get_width(), h / pix.get_height())
            cr.translate(
                (w - pix.get_width() * scale) / 2, (h - pix.get_height() * scale) / 2
            )
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, pix, 0, 0)
            cr.paint()
            if boxes.get_active():
                focus = next((k for k, w in inputs.items() if w.has_focus()), None)
                marks = media.field_words(self.ocr_boxes, suggestions.get(focus, ""))
                for i, (x, y, width, height, conf, _) in enumerate(self.ocr_boxes):
                    color = (1, 0.6, 0.03) if conf < 80 else (0.03, 0.62, 0.72)
                    if i in marks:
                        color = (0.47, 0.19, 0.96)
                    cr.rectangle(x, y, width, height)
                    cr.set_source_rgba(
                        *color, 0.35 if i in marks else 0.24 if conf < 80 else 0.08
                    )
                    cr.fill_preserve()
                    cr.set_source_rgba(*color, 0.9)
                    cr.set_line_width((2 if i in marks else 0.8) / scale)
                    cr.stroke()

        canvas.connect("draw", draw)

        def resize(value):
            nonlocal zoom
            zoom = max(1, min(4, value))
            w, h = sc.get_allocated_width() - 6, sc.get_allocated_height() - 6
            canvas.set_size_request(
                int(w * zoom) if zoom > 1 else -1, int(h * zoom) if zoom > 1 else -1
            )
            canvas.queue_draw()

        self.button(controls, "−", lambda: resize(zoom / 1.3))
        self.button(controls, "Fit", lambda: resize(1))
        self.button(controls, "+", lambda: resize(zoom * 1.3))

        def rotate():
            nonlocal pix
            if not pix:
                raise ValueError("Choose an image first.")
            rotated = pix.rotate_simple(GdkPixbuf.PixbufRotation.CLOCKWISE)
            path = self.work / f"{time.time_ns()}.png"
            rotated.savev(str(path), "png", [], [])
            self.image = path
            pix = rotated
            self.ocr_boxes = []
            resize(1)

        self.button(controls, "Rotate", rotate)
        boxes = put(controls, Gtk.CheckButton(label="Boxes"))
        boxes.set_active(True)
        boxes.connect("toggled", lambda *_: canvas.queue_draw())

        def review_state():
            return (
                read(text),
                category.get_active(),
                tuple(w.get_text() for w in inputs.values()),
            )

        def confirm_replace(message):
            dialog = Gtk.MessageDialog(
                transient_for=self,
                modal=True,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.OK_CANCEL,
                text=message,
            )
            response = dialog.run()
            dialog.destroy()
            return response == Gtk.ResponseType.OK

        def load_file(path):
            nonlocal pix, demo, baseline
            new = GdkPixbuf.Pixbuf.new_from_file(str(path))
            if (
                self.image
                and review_state() != baseline
                and not confirm_replace(
                    "Replace this review? Unsaved edits will be cleared."
                )
            ):
                return False
            self.ocr_activity = ""
            self.ocr_badge.set_text("Ready")
            demo = path == media.DEMO_INVOICE
            suggestions.clear()
            preview_heading.set_text(
                "Demo invoice  ·  Sample data" if demo else "Document preview"
            )
            left.show()
            pix = new
            self.image = path
            self.extracted = ""
            self.ocr_boxes = []
            for item in inputs.values():
                item.set_text("")
            category.set_active(0)
            text.set_text("")
            baseline = review_state()
            notice.set_text("Read text locally or type a verified transcription.")
            self.document_info.set_text(
                f"{pix.get_width()} × {pix.get_height()} px\nReady for review"
            )
            resize(1)
            return True

        def load():
            path = self.chooser(
                "Select an image",
                ["*.[pP][nN][gG]", "*.[jJ][pP][gG]", "*.[jJ][pP][eE][gG]"],
            )
            if path:
                sample = self.work / (str(time.time_ns()) + path.suffix.lower())
                shutil.copyfile(path, sample)
                load_file(sample)

        def pdf():
            path = self.chooser("Select a PDF", ["*.[pP][dD][fF]"])
            if path:
                number = page_no.get_value_as_int()
                self.background(
                    lambda: media.render_page(path, number, self.work),
                    load_file,
                    "Rendering PDF page…",
                )

        def capture(auto=False):
            path = self.work / f"{time.time_ns()}.png"

            def shot():
                shot = sp.run(
                    ["flameshot", "gui", "--raw", "--accept-on-select"],
                    stdout=sp.PIPE,
                    timeout=120,
                )
                if shot.returncode or not shot.stdout:
                    return None
                path.write_bytes(shot.stdout)
                return path

            def captured(result):
                if not result:
                    self.status.set_text("Capture cancelled. Clipboard unchanged.")
                elif load_file(result):
                    if auto:
                        recognize(True)
                    else:
                        self.status.set_text(
                            "Captured. Choose a model and press Read text."
                        )

            if self.busy:
                raise ValueError("Wait for the current task to finish.")

            def after_capture(result):
                picker.set_sensitive(True)
                captured(result)

            picker.set_sensitive(False)
            self.background(
                shot,
                after_capture,
                "Select an area to capture…",
                lambda: picker.set_sensitive(True),
            )

        self.button(imports, "Open image", load)
        self.button(imports, "Import PDF", pdf)
        label(imports, "Page", "small")
        page_no = put(imports, Gtk.SpinButton.new_with_range(1, 9999, 1))
        page_no.set_width_chars(4)
        self.button(actions, "Capture", capture)
        self.button(
            actions, "Scan", lambda: sp.Popen(["simple-scan"])
        ).set_tooltip_text("Open Document Scanner. Save your scan and import it here.")

        def recognize(auto_copy=False):
            if self.busy:
                raise ValueError("Wait for the current task to finish.")
            key = picker.get_active_id()
            if key not in models:
                raise ValueError("Choose an installed OCR model first.")
            model_name, format_name = models[key]
            if not self.image:
                raise ValueError("Choose an image first.")
            path = self.image
            before = review_state()
            if before[0] != self.extracted and not confirm_replace(
                "Run OCR again? The extracted text will replace your edited transcript."
            ):
                return

            def run():
                if key == "tesseract":
                    return (*media.read_words(path), model_name, False)
                with tempfile.TemporaryDirectory() as folder:
                    sample = Path(folder) / ("sample" + path.suffix)
                    shutil.copyfile(path, sample)
                    screen_ocr.CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
                    with (screen_ocr.CACHE / "lock").open("a") as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            raise ValueError("Another OCR request is running.")
                        try:
                            raw, stop = screen_ocr.recognize(sample, key)
                        except sp.CalledProcessError as exc:
                            raise ValueError(
                                f"{model_name} failed (exit {exc.returncode}). Try a smaller region or another model."
                            ) from exc
                        return raw, [], model_name, stop == "max_tokens"

            def report(state):
                if state.startswith("Running"):
                    self.document_info.set_text(f"{model_name}\n{format_name}\n{state}")
                    notice.set_text("Reading locally… The result will appear here.")
                elif state == "Failed":
                    self.document_info.set_text(f"{model_name}\n{format_name}\nFailed")
                    notice.set_text(
                        "Read failed. Try a smaller selection or another model."
                    )
                elif state == "No text":
                    notice.set_text("No text detected. Try a clearer image.")
                self.ocr_badge.set_text(state)
                self.ocr_activity = model_name + " · " + state
                if self.compute:
                    self.compute.pages.get_child_by_name("engines").refresh_header()

            def finish(state):
                picker.set_sensitive(True)
                report(state)

            def done(result):
                nonlocal baseline
                finish("Complete")
                if self.image == path and review_state() == before:
                    raw, self.ocr_boxes, engine, partial = result
                    if not raw.strip():
                        finish("No text")
                        self.status.set_text("No text detected. Clipboard unchanged.")
                        return
                    self.extracted = raw.strip()
                    text.set_text(self.extracted)
                    if re.search(r"\binvoice\b", self.extracted, re.IGNORECASE):
                        category.set_active(1)
                    suggestions.update(media.invoice(self.extracted))
                    show_fields()
                    if before == baseline:
                        baseline = review_state()
                    canvas.queue_draw()
                    low = [word for *_, conf, word in self.ocr_boxes if conf < 80]
                    notice.set_text(
                        ("Review flagged words: " + ", ".join(low[:5]))
                        if low
                        else "Select a label to highlight its source. Edit before approval."
                        if self.ocr_boxes and category.get_active() in (1, 2)
                        else "Check the text and fields before approval."
                    )
                    details = (
                        f"{len(low)} words below 80%"
                        if self.ocr_boxes
                        else "No word scores"
                    )
                    self.document_info.set_text(
                        f"{engine}\n{format_name}\n{len(self.extracted.split())} words\n{details}\n{time.monotonic() - started:.2f} s elapsed"
                    )
                    self.status.set_text(
                        "Read complete. Review the extracted text or press Copy."
                    )
                    if auto_copy:
                        copy_result()
                    if partial:
                        finish("Partial")
                        notice.set_text(
                            "Partial result. Select a smaller region to capture the rest."
                        )
                else:
                    finish("Edits kept")
                    notice.set_text("Kept newer edits. Run OCR again if needed.")
                    self.status.set_text("Kept newer edits. Run OCR again if needed.")

            started = time.monotonic()
            picker.set_sensitive(False)

            def tick():
                if picker.get_sensitive() or not self.ocr_activity.startswith(
                    model_name + " · Running"
                ):
                    return False
                report(f"Running · {int(time.monotonic() - started)}s")
                return True

            report("Running")
            GLib.timeout_add_seconds(1, tick)
            self.background(
                run, done, f"Running {model_name} locally…", lambda: finish("Failed")
            )

        def demo_invoice():
            if self.busy:
                raise ValueError(
                    "Let the current task finish before restarting the demo."
                )
            if load_file(media.DEMO_INVOICE):
                if picker.get_active_id() and not self.busy:
                    recognize()
                else:
                    notice.set_text(
                        "Demo invoice · Choose Read text for local OCR or select Invoice to label manually."
                    )

        def from_catalog(key, demo=False):
            if self.busy:
                raise ValueError("Wait for the current task to finish.")
            self.skip_demo = True
            try:
                self.navigate("OCR images")
            finally:
                self.skip_demo = False
            update_picker(key)
            if picker.get_active_id() != key:
                raise ValueError("Selected model unavailable. Check Model catalog.")
            if demo:
                demo_invoice()
            else:
                capture(True)

        self.capture_model = from_catalog
        self.demo_invoice = demo_invoice
        self.button(heading, "Try demo", demo_invoice)
        self.button(actions, "Read text", recognize, True)

        def metadata():
            return {
                **({"sample": "demo-invoice"} if demo else {}),
                "category": category.get_active_text(),
                "fields": {
                    k: w.get_text().strip()
                    for k, w in inputs.items()
                    if w.get_text().strip()
                }
                if category.get_active() in (1, 2)
                else {},
            }

        def export_json():
            if not self.image or not read(text):
                raise ValueError("Add the document text before exporting.")
            dialog = Gtk.FileChooserNative.new(
                "Export document", self, Gtk.FileChooserAction.SAVE, "Save", "Cancel"
            )
            dialog.set_current_name("document.json")
            dialog.set_do_overwrite_confirmation(True)
            path = (
                dialog.get_filename()
                if dialog.run() == Gtk.ResponseType.ACCEPT
                else None
            )
            dialog.destroy()
            if path:
                data.write_json(
                    Path(path),
                    {"text": read(text), "original": self.extracted, **metadata()},
                )
                self.status.set_text("Document JSON saved.")

        footer = put(body, box(False, 8))
        row = put(footer, box(False, 8))
        self.button(
            row,
            "Approve image pair",
            lambda: self.save(
                "ocr", self.image, self.extracted, read(text), metadata()
            ),
            True,
        )
        self.button(row, "Export JSON", export_json)
        row = put(footer, box(False, 8))
        self.button(row, "Review dataset", lambda: self.route("ocr"))

        def show_split():
            left.show()
            split.set_position(-1)

        self.button(row, "Split view", show_split)
        self.button(row, "Text only", left.hide)

        def fit_document(_, allocation):
            compact = allocation.width < 760 + max(0, self.zoom) * 32
            orientation = (
                Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL
            )
            if split.get_orientation() != orientation:
                split.set_orientation(orientation)
                split.set_position(-1)
            tools.set_orientation(orientation)
            footer.set_orientation(orientation)

        self.stack.connect("size-allocate", fit_document)

    def voice(self, page):
        import studio_media as media
        from speech_review import Review

        body = put(page, box(True, 7, "studio"), True)
        body.set_border_width(10)
        head = put(body, box(False, 8))
        label(head, "Personal TTS Studio", "hero", True)
        self.voice_count = label(head, "", "badge")
        label(head, "Local storage", "small")
        script = put(body, box(True, 6, "runtime"))
        top = put(script, box(False, 6))
        label(top, "Script to read aloud", "goal", True)
        prompts = [
            "Today I am working on C-Kernel-Engine, improving quantization and optimizing inference across multiple workers.",
            "Connect to P3 and check the latest GitHub pull request for the Ryzen laptop.",
            "At nine thirty tomorrow morning, open my calendar and read the first three appointments.",
            "Take a short break, look into the distance, and relax your shoulders.",
        ]

        def next_script():
            if self.recorder:
                raise ValueError("Stop recording before changing the script.")
            old = read(self.script)
            if self.take or (old and old not in prompts):
                d = Gtk.MessageDialog(
                    transient_for=self,
                    modal=True,
                    message_type=Gtk.MessageType.QUESTION,
                    buttons=Gtk.ButtonsType.OK_CANCEL,
                    text="Start another script? The current take and script will leave the editor.",
                )
                answer = d.run()
                d.destroy()
                if answer != Gtk.ResponseType.OK:
                    return
            self.stop_play()
            self.take = None
            self.voice_player.load(None)
            self.take_label.set_text("Ready to record")
            self.voice_info.set_text("24 kHz mono capture")
            self.script.set_text(
                prompts[(prompts.index(old) + 1) % len(prompts)]
                if old in prompts
                else prompts[0]
            )

        self.button(top, "Next script", next_script)
        self.script = editor(script, height=72)
        self.script.set_text(prompts[0])
        studio = put(body, box(False, 10))
        controls = put(studio, box(True, 6, "tile"))
        self.take = None
        self.take_label = label(controls, "Ready to record", "goal", wrap=True)
        self.take_label.set_max_width_chars(21)
        self.record_button = self.button(
            controls, "Record my voice", self.capture, True
        )
        self.record_button.get_style_context().add_class("mic")

        def choose():
            if self.recorder:
                raise ValueError("Stop recording first.")
            path = self.chooser("Select a recording", ["*.[wW][aA][vV]"])
            if path:
                sample = self.work / f"{time.time_ns()}.wav"
                shutil.copyfile(path, sample)
                self.load_take(sample)
                self.script.set_text("")

        self.button(controls, "Import WAV", choose)
        self.button(
            controls,
            "Approve voice sample",
            lambda: self.save(
                "voice", self.take, "", read(self.script), self.voice_stats
            ),
            True,
        )
        self.level = put(controls, Gtk.ProgressBar())
        self.level.get_style_context().add_class("training")
        self.level_text = label(controls, "Peak level   ·   —", "small")
        player = put(studio, box(True, 6, "tile"), True)
        label(player, "Original recording", "goal")
        self.voice_player = put(player, Review(self.status), True)
        label(
            player,
            "Drag to replay a section. Approval saves the full clip.",
            "small",
            wrap=True,
        )
        preview = put(body, box(True, 6, "tile"))
        line = put(preview, box(False, 8))
        label(line, "Voice comparison", "goal", True)
        label(line, "Standard voice   /   eSpeak NG", "small")
        self.preview_text = entry(
            preview, "Type a preview or leave blank to use the script above"
        )
        self.synthesis = put(preview, Review(self.status))
        self.synthesis.canvas.set_size_request(200, 42)
        self.voice_player.canvas.set_size_request(200, 63)

        def invalidate(*_):
            self.synthesis.load(None)

        self.preview_text.connect("changed", invalidate)
        self.script.connect(
            "changed",
            lambda *_: (
                invalidate() if not self.preview_text.get_text().strip() else None
            ),
        )
        row = put(body, box(False, 6))

        def generate():
            if self.recorder:
                raise ValueError("Stop recording before rendering a preview.")
            text = self.preview_text.get_text().strip() or read(self.script)
            self.stop_play()

            def done(path):
                if text != (self.preview_text.get_text().strip() or read(self.script)):
                    self.status.set_text("Preview text changed. Generate again.")
                    return
                self.synthesis.load(path)
                self.synthesis.set_sensitive(not self.recorder)
                self.status.set_text("Standard voice ready. Press Play to compare.")

            self.background(
                lambda: media.synthesize(text, self.work),
                done,
                "Generating local speech…",
            )

        self.button(row, "Generate preview", generate, True)
        self.button(row, "Voice dataset", lambda: self.route("voice"))
        label(
            row,
            "Standard voice only   ·   No cloning",
            "small",
            True,
            True,
        )
        self.voice_info = label(
            self.media_panels["My voice"],
            "24 kHz mono capture\n30 s maximum",
            "small",
            wrap=True,
        )
        self.voice_info.set_max_width_chars(19)
        self.voice_stats = {}
        self.voice_player.play.connect("clicked", lambda *_: self.synthesis.stop())
        self.synthesis.play.connect("clicked", lambda *_: self.voice_player.stop())

        def fit_voice(_, allocation):
            compact = allocation.width < 765 + max(0, self.zoom) * 32
            studio.set_orientation(
                Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL
            )
            line.set_orientation(
                Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL
            )

        self.stack.connect("size-allocate", fit_voice)

    def load_take(self, path):
        import studio_media as media

        stats = media.audio_stats(path)
        self.stop_play()
        self.take_label.set_text(self.voice_player.load(path))
        self.voice_stats = stats
        self.take = path
        peak = stats["peak_db"]
        self.level.set_fraction(10 ** (peak / 20) if peak is not None else 0)
        self.level_text.set_text(
            f"Peak  {peak:.1f} dBFS" if peak is not None else "Silent recording"
        )
        self.voice_info.set_text(
            f"{stats['rate'] / 1000:g} kHz   ·   {stats['channels']} ch\n{stats['seconds']:.2f} seconds\n{stats['full_scale_samples']} full-scale samples"
        )
        self.status.set_text("Check the audio and enter the exact spoken words.")

    def media_counts(self):
        for kind, badge in [("voice", self.voice_count), ("ocr", self.document_count)]:
            badge.set_text(f"{len(data.examples(kind))} approved")

    def capture(self):
        if self.recorder:
            return self.finish_capture()
        self.stop_play()
        self.clip = self.work / f"{time.time_ns()}.wav"
        self.recorder = sp.Popen(
            [
                "pw-record",
                "--rate=24000",
                "--channels=1",
                "--format=s16",
                str(self.clip),
            ]
        )
        self.take = None
        self.voice_player.load(None)
        self.synthesis.set_sensitive(False)
        self.level.set_fraction(0)
        self.level_text.set_text("Listening…")
        self.record_button.get_style_context().add_class("live")
        self.record_button.set_label("Stop recording")
        self.started = time.monotonic()
        self.tick = GLib.timeout_add(200, self.elapsed)
        self.elapsed()

    def elapsed(self):
        if not self.recorder:
            return False
        seconds = int(time.monotonic() - self.started)
        self.take_label.set_text(f"Recording   ·   {seconds} / 30 s")
        if self.clip.exists() and self.clip.stat().st_size > 4096:
            import numpy as np

            with self.clip.open("rb") as stream:
                stream.seek(-4000, 2)
                samples = np.frombuffer(stream.read(4000), dtype="<i2")
            peak = float(np.abs(samples.astype(np.int32)).max()) / 32768
            self.level.set_fraction(peak)
            self.level_text.set_text(
                f"Peak  {20 * np.log10(peak):.1f} dBFS" if peak else "Silent input"
            )
        if seconds >= 30 or self.recorder.poll() is not None:
            self.safe(self.finish_capture)
            return False
        return True

    def finish_capture(self):
        worker = self.recorder
        self.recorder = None
        GLib.source_remove(self.tick)
        self.record_button.get_style_context().remove_class("live")
        self.synthesis.set_sensitive(bool(self.synthesis.path))
        self.record_button.set_label("Record my voice")
        self.take_label.set_text("No recording. Check your microphone.")
        if worker.poll() is None:
            worker.send_signal(signal.SIGINT)
        try:
            worker.wait(timeout=3)
        except sp.TimeoutExpired:
            worker.kill()
            worker.wait()
            raise ValueError("Recording timed out.")
        with wave.open(str(self.clip)) as w:
            if w.getnframes() < 2400:
                raise ValueError("Recording too short.")
            self.take_label.set_text(
                f"{w.getnframes() / w.getframerate():.1f} s   ·   {w.getframerate()} Hz"
            )
        self.load_take(self.clip)

    def training(self, page):
        from studio_metrics import (
            Plot,
            predict,
            read_model,
            run_training,
            supports_intent_training,
        )
        from train_voice_intents import EXAMPLES

        kit = Path(
            os.getenv("VOICE_HOME", Path.home() / ".local/share/linuxutilities/voice")
        )
        engines = [
            Path(
                os.getenv(
                    "LINUXUTILS_CKE_ROOT", Path.home() / "Workspace/C-Kernel-Engine"
                )
            )
            / "build/libckernel_engine.so",
            kit / "run/encoder/libckernel_engine.so",
            Path.home() / ".local/share/voice-cke/current/encoder/libckernel_engine.so",
        ]
        library = next((p for p in engines if supports_intent_training(p)), None)
        self.has_engine = bool(library)
        current = data.ROOT / "intent.npz"
        candidate = data.ROOT / "intent-candidate.npz"
        body = put(page, box(True, 10, "studio"), True)
        body.set_border_width(14)
        head = put(body, box(False, 8))
        label(head, "Training Studio", "hero")
        subtitle = label(head, "Local preview only", "small", True)
        mode = combo(head, ["Simple", "Advanced"])
        train = self.button(head, "Train command model", lambda: start(), True)
        train.get_style_context().add_class("launch")
        config = put(body, box(False, 8, "tile"))
        config.set_no_show_all(True)
        label(config, "Steps", "small")
        steps = put(config, Gtk.SpinButton.new_with_range(10, 1000, 10))
        steps.set_value(100)
        label(config, "Learning rate", "small")
        rate = put(config, Gtk.SpinButton.new_with_range(0.0001, 0.1, 0.001))
        rate.set_digits(4)
        rate.set_value(0.04)
        personal = put(config, Gtk.CheckButton(label="Use approved commands"))
        personal.set_active(True)

        def options(*_):
            if mode.get_active() == 1:
                config.set_no_show_all(False)
                config.show_all()
                config.set_no_show_all(True)
            else:
                config.hide()

        mode.connect("changed", options)
        bar = put(body, box(False, 4))
        stages = []
        titles = []
        for i, title in enumerate(
            ["Model", "Dataset", "Settings", "CPU", "Train", "Evaluate", "Choose"]
        ):
            if i:
                connector = put(bar, Gtk.Separator(), True)
                connector.set_valign(Gtk.Align.CENTER)
                connector.get_style_context().add_class("connector")
            node = label(bar, str(i + 1), "node")
            node.set_xalign(0.5)
            stages.append(node)
            node.set_tooltip_text(title)
            titles.append(label(bar, title, "small"))
        metric_rows = put(body, box(False, 8))
        metric_rows.set_homogeneous(True)
        metrics = []
        for name in (
            "Progress",
            "Steps",
            "Train loss",
            "Eval loss",
            "Accuracy",
            "Phrases / s",
        ):
            if len(metrics) % 3 == 0:
                row = put(metric_rows, box(False, 8), True)
                row.set_homogeneous(True)
            card = put(row, box(True, 4, "stat"), True)
            label(card, name, "small")
            if name == "Phrases / s":
                card.set_tooltip_text(
                    "Training examples processed per second, including repeated steps."
                )
            metrics.append(label(card, "—", "metric"))
        progress = put(body, Gtk.ProgressBar())
        progress.get_style_context().add_class("training")
        plots = put(body, box(False, 10))
        plots.set_homogeneous(True)
        graphs = []
        for title, metric, legend in [
            ("Cross-entropy", "loss", "Train  /  Held out"),
            ("Command accuracy", "accuracy", "Candidate  /  Saved"),
        ]:
            card = put(plots, box(True, 4, "tile"), True)
            header = put(card, box(False, 6))
            label(header, title, "goal", True)
            legend_widget = label(header, legend, "small")
            if metric == "accuracy":
                accuracy_key = legend_widget
            graph = put(card, Plot(metric), True)
            graphs.append(graph)
        compare = put(body, box(True, 5, "tile"))
        top = put(compare, box(False, 6))
        state = label(top, "Evaluation", "goal", True)
        keep = self.button(top, "Keep saved", lambda: choose(False))
        keep.set_tooltip_text(
            "Discard the candidate and leave the saved model unchanged."
        )
        promote = self.button(top, "Use candidate", lambda: choose(True), True)
        promote.set_tooltip_text(
            "Replace the saved local preview model with this candidate."
        )
        grid = put(compare, Gtk.Grid(column_spacing=15, row_spacing=4))
        cells = []
        for i, name in enumerate(
            ["Metric", "Correct commands", "Evaluation loss", "Parameters"]
        ):
            line = []
            for j, text in enumerate([name, "Saved", "Candidate", "Change"]):
                item = Gtk.Label(label=text if i == 0 or j == 0 else "—", xalign=0)
                item.get_style_context().add_class("small" if i == 0 else "value")
                item.set_hexpand(True)
                grid.attach(item, j, i, 1, 1)
                line.append(item)
            cells.append(line)
        testrow = put(body, box(False, 6))
        source = combo(testrow, ["Candidate", "Saved"])
        test = entry(testrow, "Try a new command")
        testrow.set_child_packing(test, True, True, 0, Gtk.PackType.START)

        def preview():
            path = candidate if source.get_active() == 0 else current
            answer = predict(path, test.get_text())
            self.status.set_text(f"Predicted action   ·   {answer}   ·   Preview only")

        self.button(testrow, "Predict action", preview).set_tooltip_text(
            "Preview only. Commands never execute here."
        )
        test.connect("activate", lambda *_: self.safe(preview))
        example = put(body, box(False, 6))
        action = combo(example, list(EXAMPLES))
        phrase = entry(example, "e.g. take me to pane four")
        example.set_child_packing(phrase, True, True, 0, Gtk.PackType.START)

        def add():
            self.save("intent", None, action.get_active_text(), phrase.get_text())
            phrase.set_text("")
            update_info()

        self.button(example, "Approve example", add)

        def fit(_, allocation):
            compact = allocation.width < 805 + self.zoom * 38
            orientation = (
                Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL
            )
            for group in (plots, metric_rows, config):
                group.set_orientation(orientation)
            for w in (subtitle, *titles):
                w.set_visible(not compact)

        self.stack.connect("size-allocate", fit)
        inspector = self.training_info
        label(inspector, "Preview model", "goal")
        label(inspector, "CKE  ·  FP32  ·  CPU", "small")
        samples = label(inspector, "", "small", wrap=True)
        detail = label(inspector, "", "small", wrap=True)
        errors = label(inspector, "", "small", wrap=True)
        for w in (samples, detail, errors):
            w.set_max_width_chars(20)

        self.training_snapshot = None

        def use_snapshot(path):
            if self.busy:
                raise ValueError("Finish the current task first.")
            if path:
                from dataset_store import training_rows

                self.snapshot_size = len(training_rows(path))
            self.training_snapshot = path
            clear_snapshot.set_visible(bool(path))
            personal.set_sensitive(not path)
            update_info()

        self.use_snapshot = use_snapshot
        clear_snapshot = self.button(
            inspector, "Use live data", lambda: use_snapshot(None)
        )
        clear_snapshot.set_no_show_all(True)

        def update_info(*_):
            if self.training_snapshot:
                samples.set_text(
                    f"Snapshot {self.training_snapshot.stem[:10]}\n{self.snapshot_size} rows + 36 built in"
                )
                return
            n = (
                len(data.examples("intent"))
                if mode.get_active() == 0 or personal.get_active()
                else 0
            )
            samples.set_text(
                f"Next run   ·   {36 + n} phrases\n9 actions   ·   18 held out"
            )

        self.update_training_info = update_info
        mode.connect("changed", update_info)
        personal.connect("toggled", update_info)

        def plot(history, baseline=None):
            accuracy_key.set_text("Run  /  Saved" if baseline else "Held-out phrases")
            for graph in graphs:
                graph.set_data(history, baseline)
            values = ["—"] * 6
            fraction = 0
            if history:
                last = history[-1]
                fraction = last["step"] / last["steps"]
                values = [
                    f"{fraction:.0%}",
                    str(last["step"]),
                    f"{last['loss']:.4f}",
                    f"{last['validation']:.4f}",
                    f"{last['accuracy']:.1f}%",
                    f"{last['samples'] * last['step'] / max(1e-9, last['seconds']):,.0f}",
                ]
                detail.set_text(
                    f"{last['samples']} training phrases\nAdamW  ·  LR {last['rate']:g}\n{last['seconds'] * 1000:.1f} ms training loop"
                )
            else:
                detail.set_text(
                    "Run training to measure loss and accuracy."
                    if library
                    else "Local CKE training unavailable."
                )
            for w, v in zip(metrics, values):
                w.set_text(v)
            progress.set_fraction(fraction)

        def step(index):
            for i, w in enumerate(stages):
                w.set_text("✓" if i < index else str(i + 1))
                ctx = w.get_style_context()
                for name in ("complete", "active"):
                    ctx.remove_class(name)
                if i <= index:
                    ctx.add_class("active" if i == index else "complete")

        def refresh():
            saved = read_model(current)
            new = read_model(candidate)
            active = new or saved
            for w in (keep, promote):
                w.set_sensitive(bool(new))
            train.set_sensitive(bool(library) and not new)
            source.set_active(0 if new else 1)
            plot(active["history"] if active else [], saved if new else None)
            step(6 if new else 7 if saved else 4 if library else 3)
            keep.set_label("Keep saved" if saved else "Discard candidate")
            train.set_tooltip_text(
                "Review the pending candidate first."
                if new
                else "Run local CKE training"
                if library
                else "Install a CKE library with GEMM, softmax loss and AdamW kernels."
            )
            state.set_text(
                "Candidate ready"
                if new
                else "Saved model"
                if saved
                else "Awaiting first run"
            )
            for i, key in enumerate(("correct", "validation", "parameters"), 1):
                for col, model in enumerate((saved, new), 1):
                    value = "—"
                    if model:
                        value = (
                            f"{model[key]:.4f}"
                            if key == "validation"
                            else str(model[key])
                        )
                        if key == "correct":
                            value += f"/{model['total']}"
                    cells[i][col].set_text(value)
                ctx = cells[i][3].get_style_context()
                ctx.remove_class("good")
                ctx.remove_class("worse")
                delta = "—"
                if saved and new:
                    diff = new[key] - saved[key]
                    if key != "parameters" and diff:
                        ctx.add_class(
                            "good" if (diff > 0) == (key == "correct") else "worse"
                        )
                    delta = f"{diff:+.4f}" if key == "validation" else f"{diff:+d}"
                cells[i][3].set_text(delta)
            errors.set_text(
                (
                    "Missed commands\n" + "\n".join(active["misses"])
                    if active["misses"]
                    else "All 18 phrases correct."
                )
                if active
                else "Evaluation uses written phrases only."
            )
            update_info()

        def choose(use):
            if use:
                candidate.replace(current)
            else:
                candidate.unlink()
            refresh()
            self.status.set_text(
                "Candidate selected for local previews."
                if use
                else "Candidate discarded. Saved model unchanged."
            )

        def start():
            if self.busy or candidate.exists():
                raise ValueError(
                    "Finish the current task or review the pending candidate."
                )
            advanced = mode.get_active() == 1
            params = (
                (steps.get_value_as_int(), rate.get_value(), personal.get_active())
                if advanced
                else (100, 0.04, True)
            )
            snapshot = self.training_snapshot
            saved = read_model(current)
            train.set_sensitive(False)
            config.set_sensitive(False)
            mode.set_sensitive(False)
            example.set_sensitive(False)
            step(4)
            state.set_text("Training…")
            plot([], saved)

            def done(_=None):
                for w in (config, mode, example):
                    w.set_sensitive(True)
                refresh()
                self.safe(self.refresh_matrix)
                if candidate.exists():
                    self.status.set_text("Test the candidate, then choose a model.")

            def run():
                return run_training(
                    library,
                    candidate,
                    *params,
                    lambda trace: GLib.idle_add(plot, trace, saved),
                    snapshot=snapshot,
                )

            self.background(run, done, "Training on the local CPU…", on_error=done)

        train.set_sensitive(False)
        self.safe(refresh)

    def datasets(self, page):
        from dataset_studio import DatasetStudio

        self.datasets_ui = DatasetStudio(self, page)

    def library(self, page):
        left = self.card(
            page,
            "LOCAL   /   APPROVED",
            "Your examples",
            "Choose a collection to review or export. Removing an example deletes only its Lab copy.",
            icon="rules",
        )
        right = self.card(
            page,
            "PREVIEW",
            "Checked text",
            "Export creates a ZIP with the approved media and a JSONL file. Keep voice and screenshot archives private.",
        )
        self.collection = combo(left, data.KINDS)
        self.items = combo(left)
        self.total = label(left, "", "head", True)
        self.detail = editor(right, False)
        self.collection.connect("changed", lambda *_: self.safe(self.refresh_library))
        self.items.connect("changed", lambda *_: self.show_item())
        row = put(left, box())
        self.button(row, "Preview media", self.preview_sample)
        self.button(row, "Remove example", self.delete)
        self.button(right, "Export collection", self.export, True)
        self.safe(self.refresh_library)

    def refresh_library(self):
        self.stop_play()
        self.items.remove_all()
        self.detail.set_text("")
        self.rows = data.examples(self.collection.get_active_text())
        for i, r in enumerate(self.rows):
            self.items.append_text(f"{i + 1}    {' '.join(r['text'].split())[:32]}")
        self.total.set_text(f"{len(self.rows)} approved")
        if self.rows:
            self.items.set_active(0)

    def show_item(self):
        i = self.items.get_active()
        if i >= 0:
            row = self.rows[i]
            self.detail.set_text(
                row["text"]
                + (
                    "\n\nMetadata\n"
                    + json.dumps(row["metadata"], indent=2, ensure_ascii=False)
                    if row.get("metadata")
                    else ""
                )
                + ("\n\nOriginal\n" + row["original"] if row["original"] else "")
            )

    def preview_sample(self):
        i = self.items.get_active()
        if i < 0:
            return
        row = self.rows[i]
        if not row["media"]:
            raise ValueError("This is a text-only command.")
        path = data.ROOT / row["media"]
        if row["kind"] != "ocr":
            return self.play(path)
        image = Gtk.Image.new_from_pixbuf(
            GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 800, 550, True)
        )
        dialog = Gtk.Dialog(title="Approved image", transient_for=self, modal=True)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.get_content_area().add(image)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def delete(self):
        i = self.items.get_active()
        if i < 0:
            return
        row = self.rows[i]
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text="Remove this approved example from the Lab?",
        )
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK:
            data.remove(row["kind"], row["id"])
            self.refresh_library()

    def export(self):
        kind = self.collection.get_active_text()
        if not self.rows:
            raise ValueError("This collection is empty.")
        d = Gtk.FileChooserNative.new(
            "Export approved samples",
            self,
            Gtk.FileChooserAction.SAVE,
            "Save",
            "Cancel",
        )
        d.set_current_name(f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}.zip")
        path = d.get_filename() if d.run() == Gtk.ResponseType.ACCEPT else None
        d.destroy()
        if path:
            self.background(
                lambda: data.export(kind, Path(path)),
                lambda _: self.status.set_text("Saved " + path),
                "Exporting locally…",
            )

    def close_lab(self, *_):
        if self.busy:
            self.status.set_text("Please let the local task finish before closing.")
            return True
        if self.recorder:
            self.safe(self.finish_capture)
        self.stop_play()
        self.tmp.cleanup()
        return False


if __name__ == "__main__":
    os.umask(0o077)
    data.ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    app = Gtk.Application(
        application_id="org.linuxutilities.PersonalLab",
        flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
    )

    def command(application, request):
        window = next(
            (w for w in application.get_windows() if isinstance(w, Lab)), None
        )
        if not window:
            window = Lab()
            application.add_window(window)
            window.show_all()
        args = request.get_arguments()[1:]
        name = {
            "--catalog": "Models",
            "--compute": "Compute",
            "--ocr": "OCR images",
        }.get(args[0] if args else "", "Overview")
        window.safe(lambda: window.navigate(name))
        window.deiconify()
        window.present()
        return 0

    app.connect("command-line", command)
    sys.exit(app.run(sys.argv))
