#!/usr/bin/python3
"""Compact V4L2 controls. No streaming, capture or automatic writes on startup."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

GROUPS = {
    "Zoom & focus": ("zoom", "focus", "pan_", "tilt_", "framing"),
    "Picture": ("brightness", "contrast", "saturation", "sharpness", "hue", "gamma"),
    "Exposure": ("exposure", "metering", "gain", "backlight", "iris"),
    "White balance": ("white_balance", "red_balance", "blue_balance"),
    "Processing": (
        "noise",
        "power_line_frequency",
        "frequency",
        "dynamic_range",
        "stabilization",
        "flip",
    ),
}
LABELS = {
    "power_line_frequency": "Anti-flicker",
    "exposure_time_absolute": "Shutter (100 µs)",
    "exposure_dynamic_framerate": "Dynamic FPS",
    "white_balance_automatic": "Automatic",
    "white_balance_temperature": "Temperature (K)",
    "auto_exposure": "Exposure mode",
    "backlight_compensation": "Backlight",
    "zoom_absolute": "Zoom",
    "focus_absolute": "Focus",
}
ERRORS = (OSError, ValueError, subprocess.SubprocessError)


def parse_controls(raw):
    result = {}
    current = None
    for line in raw.splitlines():
        match = re.match(r"\s*(\w+)\s+0x[\da-fA-F]+\s+\(([^)]+)\)\s*:\s*(.*)", line)
        if match:
            key, kind, attrs = match.groups()
            current = None
            group = next(
                (
                    name
                    for name, tags in GROUPS.items()
                    if any(tag in key for tag in tags)
                ),
                None,
            )
            if (
                not group
                or kind not in ("bool", "int", "menu", "intmenu")
                or "relative" in key
                or "continuous" in key
            ):
                continue
            info = {
                k: int(v)
                for k, v in re.findall(r"(min|max|step|value|default)=(-?\d+)", attrs)
            }
            if "value" not in info or (
                kind == "int" and not {"min", "max"} <= info.keys()
            ):
                continue
            current = dict(
                info,
                kind=kind,
                group=group,
                choices={},
                enabled=not any(
                    flag in attrs
                    for flag in ("inactive", "read-only", "disabled", "grabbed")
                ),
            )
            result[key] = current
        elif current is not None and (
            option := re.fullmatch(r"\s*(-?\d+):\s*(.+)", line)
        ):
            current["choices"][int(option[1])] = option[2]
    return result


def v4l(device, *args):
    result = subprocess.run(
        ["v4l2-ctl", "-d", device, *args],
        env=dict(os.environ, LC_ALL="C"),
        timeout=3,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError(
            (result.stderr or result.stdout or "Camera unavailable").strip()[:150]
        )
    return result.stdout


def devices():
    for node in sorted(Path("/sys/class/video4linux").glob("video*")):
        try:
            path = "/dev/" + node.name
            if (node / "index").read_text().strip() != "0":
                continue
            if "Video Capture" not in v4l(path, "-D").split("Device Caps")[-1]:
                continue
            name = (node / "name").read_text().strip().split(":")[0]
            stable = next(
                (
                    p
                    for p in Path("/dev/v4l/by-id").glob("*")
                    if p.resolve() == Path(path)
                ),
                None,
            )
            yield str(stable or path), f"{name}  ·  {node.name}"
        except ERRORS:
            continue


def button(label, fn):
    b = Gtk.Button(label=label)
    b.connect("clicked", lambda *_: fn())
    return b


class Camera(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Camera • LinuxUtilities")
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_default_size(
            410, min(820, self.get_display().get_monitor(0).get_workarea().height - 100)
        )
        self.set_keep_above(True)
        self.pending = {}
        self.collapsed = set()
        self.set_name("camera")
        css = Gtk.CssProvider()
        css.load_from_data(b"""
        #camera {background:#13191f;color:#e5edf5;}
        #camera .section {background:#202932;border-radius:9px;padding:10px;}
        #camera label {color:#e5edf5;}
        #camera button, #camera spinbutton, #camera spinbutton entry {background:#304151; color:#eff6ff; border-color:#465867; text-shadow:none;box-shadow:none;}
        #camera button:hover {background:#3c5869;} #camera button:checked {background:#09695f;}
        #camera *:disabled {color:#92a3b2;} #camera button label {text-shadow:none;}
        #camera .heading {font-weight:bold;color:#8addcc;}
        #camera scale highlight {background:#35baa8;}
        #camera .note {color:#b0bfd0;font-size:0.92em;}
        """)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, margin=12)
        self.add(root)
        head = Gtk.Box(spacing=6)
        title = Gtk.Label(label="CAMERA", xalign=0)
        title.get_style_context().add_class("heading")
        head.pack_start(title, True, True, 0)
        pin = Gtk.ToggleButton(label="On top", active=True)
        pin.connect("toggled", lambda w: self.set_keep_above(w.get_active()))
        head.add(pin)
        head.add(button("Refresh", self.scan))
        root.add(head)
        self.pick = Gtk.ComboBoxText()
        self.pick.connect("changed", self.read)
        root.add(self.pick)
        bar = Gtk.Box(spacing=5, homogeneous=True)
        self.save_btn = button("Save preset", self.save)
        self.load_btn = button("Apply preset", self.restore)
        bar.add(self.save_btn)
        bar.add(self.load_btn)
        root.add(bar)
        self.status = Gtk.Label(xalign=0, wrap=True, max_width_chars=43)
        self.status.get_style_context().add_class("note")
        root.add(self.status)
        self.sections = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.sections)
        root.pack_start(scroll, True, True, 0)
        self.scan()
        self.connect("destroy", lambda *_: self.cancel())
        self.show_all()

    def scan(self):
        active = self.pick.get_active_id()
        self.pick.remove_all()
        for path, name in devices():
            self.pick.append(path, name)
        if not active or not self.pick.set_active_id(active):
            self.pick.set_active(0)
        if not self.pick.get_active_id():
            self.read()

    def cancel(self):
        for source in self.pending.values():
            GLib.source_remove(source)
        self.pending.clear()

    def read(self, *_):
        self.cancel()
        dev = self.pick.get_active_id()
        for w in self.sections.get_children():
            w.destroy()
        self.save_btn.set_sensitive(False)
        self.load_btn.set_sensitive(False)
        if not dev:
            self.status.set_text(
                "No video input. Connect a camera and refresh. Requires v4l2-ctl."
            )
            return
        try:
            self.controls = parse_controls(v4l(dev, "-L"))
        except ERRORS as e:
            self.status.set_text(str(e))
            return
        if not self.controls:
            self.status.set_text(
                "This input exposes no supported picture controls. For an HDMI feed, adjust the source camera or use an OBS filter."
            )
            return
        self.preset = (
            Path(GLib.get_user_config_dir())
            / "linuxutilities/cameras"
            / (hashlib.sha256(dev.encode()).hexdigest() + ".json")
        )
        self.save_btn.set_sensitive(True)
        self.load_btn.set_sensitive(self.preset.exists())
        self.status.set_text("Live device settings   ·   Preview in OBS or your call")
        for name in GROUPS:
            keys = [k for k, c in self.controls.items() if c["group"] == name]
            if not keys:
                continue
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
            card.get_style_context().add_class("section")
            top = Gtk.Box(spacing=4)
            exp = Gtk.Expander(label=name, expanded=name not in self.collapsed)
            exp.connect("notify::expanded", self.fold, name)
            top.pack_start(exp, True, True, 0)
            top.add(
                button(
                    "Reset",
                    lambda ks=keys: self.apply(
                        {
                            k: self.controls[k]["default"]
                            for k in ks
                            if "default" in self.controls[k]
                        }
                    ),
                )
            )
            card.add(top)
            reveal = Gtk.Revealer(reveal_child=exp.get_expanded())
            exp.bind_property("expanded", reveal, "reveal-child", 0)
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for k in keys:
                rows.add(self.control(k, self.controls[k]))
            reveal.add(rows)
            card.add(reveal)
            self.sections.add(card)
        self.sections.show_all()

    def fold(self, w, _, name):
        if w.get_expanded():
            self.collapsed.discard(name)
        else:
            self.collapsed.add(name)

    def control(self, key, c):
        row = Gtk.Box(spacing=6)
        title = Gtk.Label(
            label=LABELS.get(key, key.replace("_", " ").capitalize()),
            xalign=0,
            wrap=True,
            max_width_chars=16,
        )
        title.set_size_request(116, -1)
        row.pack_start(title, False, False, 0)
        row.set_sensitive(c["enabled"])
        val = c["value"]
        if c["kind"] == "bool":
            widget = Gtk.Switch(active=bool(val), halign=Gtk.Align.END)
            widget.connect(
                "notify::active", lambda w, _: self.apply({key: int(w.get_active())})
            )
        elif c["kind"] in ("menu", "intmenu"):
            widget = Gtk.ComboBoxText()
            for n, name in c["choices"].items():
                widget.append(str(n), name)
            widget.set_active_id(str(val))
            widget.connect(
                "changed",
                lambda w: (
                    self.apply({key: int(w.get_active_id())})
                    if w.get_active_id()
                    else None
                ),
            )
        else:
            a = Gtk.Adjustment(
                value=val,
                lower=c["min"],
                upper=c["max"],
                step_increment=c.get("step", 1),
                page_increment=10,
            )
            slider = Gtk.Scale(
                orientation=Gtk.Orientation.HORIZONTAL,
                adjustment=a,
                draw_value=False,
                digits=0,
            )
            slider.set_round_digits(0)
            widget = Gtk.Box(spacing=5)
            widget.pack_start(slider, True, True, 0)
            widget.add(
                Gtk.SpinButton(adjustment=a, digits=0, climb_rate=1, width_chars=4)
            )
            a.connect(
                "value-changed", lambda adj: self.schedule(key, int(adj.get_value()))
            )
        row.pack_start(widget, True, True, 0)
        return row

    def schedule(self, key, val):
        if key in self.pending:
            GLib.source_remove(self.pending[key])
        self.pending[key] = GLib.timeout_add(110, self.write, key, val)

    def write(self, key, val):
        self.pending.pop(key, None)
        try:
            v4l(self.pick.get_active_id(), "--set-ctrl", f"{key}={val}")
            self.controls[key]["value"] = val
            self.status.set_text("Applied   ·   " + key.replace("_", " "))
        except ERRORS as e:
            self.read()
            self.status.set_text(str(e))
        return False

    def save(self):
        try:
            controls = parse_controls(v4l(self.pick.get_active_id(), "-L"))
            self.preset.parent.mkdir(parents=True, exist_ok=True)
            self.preset.write_text(
                json.dumps({k: c["value"] for k, c in controls.items() if c["enabled"]})
            )
            self.load_btn.set_sensitive(True)
            self.status.set_text("Saved on this computer for this input.")
        except ERRORS as e:
            self.status.set_text(str(e))

    def restore(self):
        try:
            self.apply(json.loads(self.preset.read_text()))
        except ERRORS as e:
            self.status.set_text(str(e))

    def apply(self, values):
        dev = self.pick.get_active_id()
        failure = None
        try:
            # Auto modes change which manual controls accept writes.
            for automatic in (True, False):
                for k, c in parse_controls(v4l(dev, "-L")).items():
                    if (
                        ("auto" in k) != automatic
                        or k not in values
                        or not c["enabled"]
                    ):
                        continue
                    v = values[k]
                    if type(v) != int or v == c["value"]:
                        continue
                    if c["kind"] == "int" and not c["min"] <= v <= c["max"]:
                        continue
                    if c["kind"] == "bool" and v not in (0, 1):
                        continue
                    if c["kind"].endswith("menu") and v not in c["choices"]:
                        continue
                    v4l(dev, "--set-ctrl", f"{k}={v}")
        except ERRORS as e:
            failure = str(e)
        self.read()
        self.status.set_text(failure or "Applied available settings.")


def main():
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    app = Gtk.Application(application_id="com.antshiv.StudioCamera")
    app.connect(
        "activate", lambda app: (app.get_active_window() or Camera(app)).present()
    )
    app.run()


if __name__ == "__main__":
    main()
