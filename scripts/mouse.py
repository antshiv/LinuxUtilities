"""Desktop mouse controls. Only write to a verified X11 mouse on explicit Apply."""

import argparse
import os
import re
import shutil
import subprocess as sp
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import mouse_backends as backend
from hardware import can_install, inventory, read

TOOLS = {
    "input-remapper": (
        "Input Remapper",
        "input-remapper-gtk",
        "Keyboard shortcuts and macros on X11 and Wayland.",
        "https://github.com/sezanzeb/input-remapper",
    ),
    "solaar": (
        "Solaar",
        "solaar",
        "Pair and customize supported Logitech devices.",
        "https://pwr-solaar.github.io/Solaar/",
    ),
    "piper": (
        "Piper",
        "piper",
        "DPI, lighting and profiles on supported gaming mice.",
        "https://github.com/libratbag/piper",
    ),
    "xinput": (
        "XInput",
        "xinput",
        "Enable pointer controls in native X11 sessions.",
        "https://www.x.org/",
    ),
}
PROPS = {
    "speed": "libinput Accel Speed",
    "natural": "libinput Natural Scrolling Enabled",
    "left": "libinput Left Handed Enabled",
}
ROLES = {
    0: "Disabled",
    1: "Primary",
    2: "Middle",
    3: "Secondary",
    4: "Scroll up",
    5: "Scroll down",
    6: "Scroll left",
    7: "Scroll right",
    8: "Back",
    9: "Forward",
}


@dataclass(frozen=True)
class Mouse:
    name: str
    bus: str
    product: str
    node: str
    source: Path


def mice(base=Path("/sys/class/input")):
    found = []
    for path in sorted(base.glob("mouse[0-9]*/device")):
        bus = read(path / "id/bustype")
        name = read(path / "name")
        if bus not in {"0003", "0005"} or re.search(
            "touchpad|trackpoint|touchscreen", name, re.IGNORECASE
        ):
            continue
        if not name or not read(path / "capabilities/rel").strip("0 "):
            continue
        product = read(path / "id/vendor") + ":" + read(path / "id/product")
        for event in path.glob("event[0-9]*"):
            found.append(
                Mouse(
                    name,
                    "Bluetooth" if bus == "0005" else "USB",
                    product,
                    "/dev/input/" + event.name,
                    path.resolve(),
                )
            )
    return found


def native_x11():
    return bool(
        os.getenv("DISPLAY")
        and os.getenv("XDG_SESSION_TYPE", "").lower() != "wayland"
        and not os.getenv("WAYLAND_DISPLAY")
    )


def xi(*args):
    if not native_x11():
        raise ValueError("X11 controls are unavailable in this session.")
    result = sp.run(
        ["xinput", *map(str, args)],
        env=dict(os.environ, LC_ALL="C"),
        text=True,
        capture_output=True,
        timeout=3,
        check=True,
    )
    return result.stdout.strip()


def properties(raw):
    result = {}
    for line in raw.splitlines():
        for key, prop in PROPS.items():
            match = re.fullmatch(
                re.escape(prop) + r" \(\d+\):\s*(-?\d+(?:\.\d+)?)", line.strip()
            )
            if match:
                result[key] = float(match[1]) if key == "speed" else int(match[1])
    return result


def snapshot(mouse):
    if mouse not in mice():
        raise ValueError("Mouse disconnected or changed. Refresh to continue.")
    for line in xi("list", "--short").splitlines():
        match = re.search(r"id=(\d+)\s+\[slave\s+pointer", line)
        if not match or mouse.name not in line:
            continue
        device = match[1]
        raw = xi("list-props", device)
        if f'"{mouse.node}"' not in raw:
            continue
        state = properties(raw)
        state["buttons"] = tuple(map(int, xi("get-button-map", device).split()))
        return device, state
    raise ValueError("No matching X11 mouse. Reconnect and refresh.")


def validate(before, after):
    if set(before) != set(after):
        raise ValueError("Mouse features changed.")
    for key in PROPS.keys() & after.keys():
        if not (-1 <= after[key] <= 1 if key == "speed" else after[key] in (0, 1)):
            raise ValueError("Invalid pointer setting")
    old, new = before["buttons"], after["buttons"]
    if (
        len(new) != len(old)
        or new[:7] != old[:7]
        or any(not isinstance(v, int) or v < 0 or v > 255 for v in new)
    ):
        raise ValueError("Primary buttons and wheel must stay intact.")
    if any(old[i] in (1, 3) and old[i] != new[i] for i in range(len(old))):
        raise ValueError("Primary clicks are protected.")


def write(device, key, value):
    if key == "buttons":
        xi("set-button-map", device, *value)
    else:
        xi("set-prop", device, PROPS[key], value)


def restore(mouse, device, before, attempted):
    current, state = snapshot(mouse)
    if current != device:
        raise ValueError("Mouse changed. Reconnect to reset the X11 settings.")
    for key in reversed(attempted):
        if state[key] != before[key]:
            try:
                write(device, key, before[key])
            except (OSError, sp.SubprocessError):
                # Attempt the other settings even if one property fails.
                continue
    if snapshot(mouse) != (device, before):
        raise ValueError("Restore incomplete. Reconnect the mouse.")


def apply(mouse, device, before, after):
    validate(before, after)
    if snapshot(mouse) != (device, before):
        raise ValueError("Mouse or settings changed. Refresh before applying.")
    changes = []
    try:
        for key, value in after.items():
            if value != before[key]:
                changes.append(key)
                write(device, key, value)
        if snapshot(mouse) != (device, after):
            raise ValueError("The mouse rejected a setting. Try fewer changes.")
    except (OSError, ValueError, sp.SubprocessError):
        restore(mouse, device, before, changes)
        raise
    return changes


def install(package):
    title, exe, _, url = TOOLS[package]
    if shutil.which(exe):
        return 0
    if not can_install():
        print("Installation guide", url)
        return 1
    print("Optional system package:", package)
    if package == "input-remapper":
        print("Includes a system service with access to input devices.")
    elif package == "solaar":
        print("Includes local access rules for Logitech devices and virtual input.")
    if input(
        f"Install {title} and required dependencies? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        return 0
    result = sp.run(
        [
            "sudo",
            "apt-get",
            "install",
            "--no-install-recommends",
            "--no-remove",
            package,
        ],
        check=False,
    )
    if result.returncode or not shutil.which(exe):
        print("Installation incomplete. See", url)
        return 1
    print(
        "Installed",
        title,
        "· reopen the tool from Mouse. Reconnect the device if needed.",
    )
    return 0


def illustration(area, cr):
    import math

    import cairo

    cr.translate(area.get_allocated_width() / 2, area.get_allocated_height() / 2)
    scale = min(area.get_allocated_width() / 340, area.get_allocated_height() / 300)
    cr.scale(scale, scale)

    def color(hexcode, alpha=1):
        return (*(v / 255 for v in bytes.fromhex(hexcode)), alpha)

    def paint(hexcode, alpha=1):
        cr.set_source_rgba(*color(hexcode, alpha))
        cr.fill()

    def path(points):
        cr.move_to(*points[0])
        for point in points[1:]:
            if len(point) == 6:
                cr.curve_to(*point)
            else:
                cr.line_to(*point)

    def stroke(value, width):
        cr.set_source_rgba(*color(value))
        cr.set_line_width(width)
        cr.stroke()

    def gradient(*values):
        g = cairo.LinearGradient(-84, -88, 72, 28)
        for n, v in enumerate(values):
            g.add_color_stop_rgba(n / (len(values) - 1), *color(v))
        cr.set_source(g)
        cr.fill()

    for r in [113, 139, 166]:
        cr.arc(0, 0, r, 0, math.tau)
        stroke("26393d", 0.8)
    cr.save()
    cr.scale(1, 1.43)
    shadow = cairo.RadialGradient(0, 8, 62, 0, 8, 94)
    shadow.add_color_stop_rgba(0, 0, 0, 0, 0.64)
    shadow.add_color_stop_rgba(1, 0, 0, 0, 0)
    cr.arc(0, 8, 94, 0, math.tau)
    cr.set_source(shadow)
    cr.fill()
    cr.restore()
    shell = [
        (-69, -96),
        (-54, -143, 53, -143, 73, -83),
        (84, -47, 98, 55, 65, 103),
        (44, 136, -20, 139, -60, 108),
        (-104, 75, -65, 13, -72, -33),
        (-76, -53, -76, -78, -69, -96),
    ]
    path(shell)
    gradient("69747c", "21292e", "0a1014", "35424b")
    path(
        [
            (-65, -83),
            (-54, -138, 47, -142, 68, -83),
            (78, -48, 85, 62, 56, 98),
            (20, 143, -54, 116, -61, 70),
            (-64, 32, -50, 6, -60, -34),
            (-66, -55, -68, -74, -65, -83),
        ]
    )
    gradient("828e94", "495660", "303c43", "202830")
    path(
        [
            (-65, -83),
            (-57, -114, -28, -123, -8, -123),
            (-9, -74),
            (-8, -36, -25, -12, -59, -25),
            (-64, -48, -68, -66, -65, -83),
        ]
    )
    gradient("b0bbc1", "63717a", "40515b")
    path(
        [
            (10, -123),
            (36, -122, 62, -107, 68, -83),
            (74, -59, 76, -44, 75, -25),
            (37, -12, 12, -31, 11, -62),
            (10, -123),
        ]
    )
    gradient("adbac4", "74828a", "47525d")
    path([(-60, -25), (-3, -12, 27, -13, 75, -25)])
    stroke("131c23", 2)
    for x in [-9, 10]:
        path([(x, -122), (x, -22)])
        stroke("172024", 1.6)

    def pill(x, y, w, h, code):
        cr.new_sub_path()
        cr.arc(x, y + w / 2, w / 2, math.pi, math.tau)
        cr.arc(x, y + h - w / 2, w / 2, 0, math.pi)
        cr.close_path()
        paint(code)

    pill(0, -97, 18, 50, "0e171d")
    pill(0, -94, 13, 43, "88959b")
    for y in range(-89, -54, 4):
        cr.rectangle(-6, y, 12, 2)
        paint("394852")
    pill(0, -12, 16, 26, "16242a")
    pill(0, -9, 10, 20, "536269")
    for y in [-24, 6]:
        pill(-67, y, 10, 27, "121b22")
        pill(-68, y + 2, 7, 22, "61747c")
    for n, x, y in [
        (1, -38, -68),
        (2, 0, -73),
        (3, 43, -68),
        (8, -68, 18),
        (9, -68, -11),
    ]:
        active = area.hit == n
        cr.arc(x, y, 14, 0, math.tau)
        paint("94ebc4", 1 if active else 0.22)
        cr.arc(x, y, 9, 0, math.tau)
        paint("a5ffe1" if active else "17242e")
        cr.select_font_face("sans-serif", 0, 1)
        cr.set_font_size(11)
        cr.move_to(x - 3.8, y + 4)
        cr.text_path(str(n))
        paint("12242b" if active else "c4ffe8")


def gui():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import network_brand
    from desktop_runtime import terminal_command
    from gi.repository import Gdk, GLib, Gtk

    win = Gtk.Window(title="LinuxUtilities · Mouse")
    win.connect("destroy", Gtk.main_quit)
    network_brand.apply(win)
    win.set_default_size(920, 710)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #compute {background:#10181c}
    #compute .panel {background:#19282e;border-radius:16px;padding:16px}
    #compute label.section {color:#9cebc9;letter-spacing:1px;font-size:15px}
    #compute button {background:#294047;box-shadow:none}
    #compute stackswitcher button:checked {background:#417666}
    #compute button:hover {background:#36575f}
    #compute button.primary {background:#9cebc9}
    #compute button.primary label {color:#112527}
    #compute button:disabled {opacity:.5}
    #compute scale trough {background:#36535f;border:0;min-height:4px}
    #compute scale highlight {background:#9cebc9}
    #compute scale slider {background:#c9ffe7;border-radius:50%;border:none}
    #compute switch:checked {background:#57b790}
    #compute combobox cellview {color:#edf8fa}
    #compute combobox {font-family:Oswald;font-size:16px}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 800)

    def label(text, style="meta"):
        obj = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=55)
        obj.get_style_context().add_class(style)
        return obj

    def box(vertical=False, style=None):
        obj = Gtk.Box(
            spacing=10,
            orientation=Gtk.Orientation.VERTICAL
            if vertical
            else Gtk.Orientation.HORIZONTAL,
        )
        if style:
            obj.get_style_context().add_class(style)
        return obj

    def pack(parent, item):
        parent.pack_start(item, True, True, 0)
        return item

    def btn(title, callback, style=None):
        obj = Gtk.Button(label=title, valign=Gtk.Align.CENTER)
        if style:
            obj.get_style_context().add_class(style)

        def click(_):
            try:
                callback()
            except (ValueError, OSError, sp.SubprocessError) as exc:
                status.set_text(str(exc))

        obj.connect("clicked", click)
        return obj

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15, margin=20)
    win.add(root)
    header = network_brand.header(root, "MOUSE")
    header.add(btn("Refresh", lambda: refresh()))
    body = pack(root, box())
    left = box(True, "panel")
    left.set_size_request(325, -1)
    body.add(left)
    left.add(label("CONNECTED MICE", "section"))
    select = Gtk.ComboBoxText()
    left.add(select)
    connection = label("")
    left.add(connection)
    area = Gtk.DrawingArea(height_request=240)
    area.hit = None
    area.connect("draw", illustration)
    pack(left, area)
    tester = label("Click or scroll on the illustration to test your mouse.")
    left.add(tester)
    left.add(label("Illustration shows common button positions."))

    def test(event, n):
        source = event.get_source_device()
        if (
            source
            and select.get_active() >= 0
            and source.get_name() != devices[select.get_active()].name
        ):
            tester.set_text("Input from another device · " + source.get_name())
            return

        area.hit = n
        area.queue_draw()
        tester.set_text(f"Last input   ·   {n}   ·   {ROLES.get(n, 'Extra button')}")

    area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.SCROLL_MASK)
    area.connect("button-press-event", lambda w, e: test(e, e.button) or True)

    def scroll_test(_, event):
        if event.direction != Gdk.ScrollDirection.SMOOTH:
            test(event, int(event.direction) + 4)
        return True

    area.connect("scroll-event", scroll_test)
    right = pack(body, box(True))
    stack = Gtk.Stack()
    right.add(Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.CENTER))
    pack(right, stack)

    def page(name):
        panel = box(True, "panel")
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(panel)
        stack.add_titled(scroll, name, name)
        return panel

    controls = page("Customize")
    shortcuts = page("Shortcuts")
    sensor = page("Sensor")
    tools = page("Apps & macros")
    actions = box()
    right.add(actions)
    stack.connect(
        "notify::visible-child-name",
        lambda *_: actions.set_visible(stack.get_visible_child_name() == "Customize"),
    )
    status = label("")
    root.add(status)
    devices = []

    def row(parent, text, control):
        line = box()
        pack(line, label(text))
        line.add(control)
        parent.add(line)
        control.get_accessible().set_name(text)

    def get_tool(package):
        title, exe, _, url = TOOLS[package]
        if shutil.which(exe):
            sp.Popen([exe])
        elif can_install():
            proc = sp.Popen(
                terminal_command(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "install",
                        package,
                        "--wait",
                    ]
                )
            )
            status.set_text(
                f"Confirm {title} installation in the terminal. Refresh after installing."
            )

            def poll():
                if proc.poll() is None and not shutil.which(exe):
                    return True
                render_tools()
                render_sensor()
                status.set_text(
                    "Press Refresh to reload device controls after installation."
                )
                return False

            GLib.timeout_add_seconds(2, poll)
        else:
            Gtk.show_uri_on_window(win, url, 0)

    def render_tools():
        for item in tools.get_children():
            item.destroy()
        tools.add(label("OPTIONAL TOOLS", "section"))
        for key, (title, exe, detail, _) in TOOLS.items():
            if key == "xinput" and (not native_x11() or shutil.which("xinput")):
                continue
            action = (
                "Open" if shutil.which(exe) else "Install" if can_install() else "Guide"
            )
            line = box()
            text = pack(line, box(True))
            text.add(label(title, "ready"))
            text.add(label(detail))
            line.add(btn(action, lambda k=key: get_tool(k)))
            tools.add(line)
        tools.add(
            label(
                "Use Shortcuts for common keyboard actions. Open Input Remapper here for custom macros, button recording and autoload."
            )
        )
        tools.show_all()

    def confirm_action(text):
        dialog = Gtk.MessageDialog(
            transient_for=win,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=text,
            buttons=Gtk.ButtonsType.OK_CANCEL,
        )
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        try:
            return dialog.run() == Gtk.ResponseType.OK
        finally:
            dialog.destroy()

    def background(job, done):
        right.set_sensitive(False)
        header.set_sensitive(False)
        select.set_sensitive(False)
        status.set_text("Checking device settings…")

        def finish(result, error):
            right.set_sensitive(True)
            header.set_sensitive(True)
            select.set_sensitive(bool(devices))
            if error:
                status.set_text(error)
            else:
                done(result)

        def work():
            try:
                result = job()
            except (ValueError, OSError, sp.SubprocessError) as exc:
                GLib.idle_add(finish, None, str(exc))
            else:
                GLib.idle_add(finish, result, None)

        threading.Thread(target=work, daemon=True).start()

    def shortcuts_editor(mouse):
        shortcuts.add(label("KEYBOARD SHORTCUTS   /   INPUT REMAPPER 2", "section"))
        available = backend.supported_buttons(mouse)
        if not available:
            shortcuts.add(
                label(
                    "No supported side buttons reported. Try recording input in Input Remapper."
                )
            )
            return
        if sum(dev.name == mouse.name for dev in devices) > 1:
            shortcuts.add(
                label(
                    "Multiple mice share this preset name. Use Input Remapper to select the device."
                )
            )
            return
        try:
            previous = backend.read_preset(mouse)
        except (ValueError, OSError) as exc:
            shortcuts.add(label(str(exc)))
            return
        shortcuts.add(
            label(
                "These are Linux button names. Leave a button unchanged to keep its normal action."
            )
        )
        entries = {}
        for code, name in available.items():
            combo = Gtk.ComboBoxText()
            combo.append("none", "Unchanged")
            for action in backend.ACTIONS:
                combo.append(action, action)
            combo.set_active_id(previous.get(code, "none"))
            entries[code] = combo
            row(shortcuts, f"{name}   ·   {code}", combo)

        def selection():
            return {
                code: entry.get_active_id()
                for code, entry in entries.items()
                if entry.get_active_id() != "none"
            }

        def verify():
            current = mice()
            if (
                mouse not in current
                or sum(dev.name == mouse.name for dev in current) != 1
            ):
                raise ValueError("Device changed. Refresh before continuing.")

        def save():
            verify()
            choices = selection()
            backend.save_preset(mouse, previous, choices)
            previous.clear()
            previous.update(choices)
            status.set_text(
                "Saved the LinuxUtilities preset. Use Input Remapper to run it or configure autoload."
            )

        def activate(start):
            if start and (
                not previous
                or previous != selection()
                or previous != backend.read_preset(mouse)
            ):
                raise ValueError("Save the selected shortcuts first.")
            message = (
                "Replace any active Input Remapper preset on this device with LinuxUtilities?"
                if start
                else "Stop the active Input Remapper preset on this device?"
            )
            if not confirm_action(message):
                return

            def job():
                verify()
                backend.remap(mouse, start)

            background(
                job,
                lambda _: status.set_text(
                    "Start requested. Test a shortcut in an app."
                    if start
                    else "Stop requested."
                ),
            )

        line = box()
        pack(line, btn("Save preset", save, "primary"))
        if shutil.which("input-remapper-control"):
            line.add(btn("Start", lambda: activate(True)))
            line.add(btn("Stop", lambda: activate(False)))
        else:
            line.add(btn("Get Input Remapper", lambda: get_tool("input-remapper")))
        shortcuts.add(line)
        shortcuts.add(
            label(
                "Saving creates a LinuxUtilities preset for this model. Input Remapper is required to run it. Avoid assigning the same button under Customize."
            )
        )

    def render_sensor():
        for item in sensor.get_children():
            item.destroy()
        sensor.add(label("SENSOR, WHEEL & LIGHTING", "section"))
        sensor.add(
            label(
                "Scan for compatible mice using Solaar or Piper’s ratbagd service. Each result names its own hardware, independently of the pointer selected on the left."
            )
        )
        results = box(True)

        def display(settings):
            for item in results.get_children():
                item.destroy()
            if not settings:
                results.add(
                    label(
                        "No supported settings reported. Wake the mouse and check the vendor tool under Apps & macros."
                    )
                )
            titles = {
                "dpi": "DPI",
                "profile": "Active profile",
                "thumb-scroll-invert": "Reverse thumb wheel",
                "hires-smooth-invert": "Reverse wheel",
                "hires-smooth-resolution": "High-resolution wheel",
            }
            for setting in settings:
                line = box()
                text = pack(line, box(True))
                text.add(label(setting.name, "ready"))
                text.add(label(titles.get(setting.key, setting.key)))
                selector = Gtk.ComboBoxText(valign=Gtk.Align.CENTER)
                for value in setting.options:
                    selector.append(value, value)
                selector.set_active_id(setting.current)
                line.add(selector)
                line.add(btn("Set", lambda s=setting, c=selector: commit(s, c)))
                results.add(line)
            results.show_all()
            status.set_text(
                "Scan complete. Choose a supported value and select Set to apply."
            )

        def scan(app):
            return (
                backend.solaar_settings if app == "solaar" else backend.ratbag_settings
            )

        def commit(setting, combo):
            value = combo.get_active_id()
            if value == setting.current:
                raise ValueError("Choose a new value.")
            if not confirm_action(
                f"Change {setting.key} on {setting.name} from {setting.current} to {value}? This may persist on the device."
            ):
                return

            def verified(settings):
                display(settings)
                status.set_text("Device confirmed the new value.")

            background(lambda: backend.change(setting, value), verified)

        def discover(app):
            for item in results.get_children():
                item.destroy()
            background(scan(app), display)

        buttons = box()
        for app, title, package in [
            ("solaar", "Solaar", "solaar"),
            ("ratbagctl", "Piper", "piper"),
        ]:
            if shutil.which(app):
                pack(
                    buttons,
                    btn("Scan · " + title, lambda a=app: discover(a), "primary"),
                )
            else:
                pack(buttons, btn("Get " + title, lambda p=package: get_tool(p)))
        sensor.add(buttons)
        sensor.add(results)
        sensor.add(
            label(
                "This page only offers values the device reports. Use Customize for desktop speed even if hardware DPI is unavailable."
            )
        )
        sensor.show_all()

    def render(*_):
        for item in shortcuts.get_children():
            item.destroy()
        if select.get_active() >= 0:
            shortcuts_editor(devices[select.get_active()])
        else:
            shortcuts.add(label("Connect a mouse and press Refresh."))
        shortcuts.show_all()
        for item in controls.get_children() + actions.get_children():
            item.destroy()
        area.hit = None
        area.queue_draw()
        tester.set_text("Click or scroll on the illustration to test your mouse.")
        index = select.get_active()
        connection.set_text("")
        if index < 0:
            controls.add(label("Connect a USB or Bluetooth mouse and press Refresh."))
        else:
            mouse = devices[index]
            connection.set_text(f"{mouse.bus}   ·   {mouse.product}")
            try:
                if not native_x11():
                    raise ValueError(
                        "Use Input Remapper for button programming on Wayland."
                    )
                if not shutil.which("xinput"):
                    raise ValueError(
                        "Install XInput under Apps & macros to enable controls."
                    )
                device, before = snapshot(mouse)
                editor(mouse, device, before)
            except (ValueError, OSError, sp.SubprocessError) as exc:
                controls.add(label(str(exc)))
        controls.show_all()
        actions.show_all()
        actions.set_visible(stack.get_visible_child_name() == "Customize")

    def editor(mouse, device, before):
        fields = {}
        controls.add(label("POINTER", "section"))
        if "speed" in before:
            speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1, 1, 0.01)
            speed.set_hexpand(True)
            speed.set_value(before["speed"])
            speed.set_value_pos(Gtk.PositionType.RIGHT)
            fields["speed"] = lambda: round(speed.get_value(), 6)
            row(controls, "Speed", speed)
        for key, title in [
            ("natural", "Natural scrolling"),
            ("left", "Left-handed mode"),
        ]:
            if key in before:
                switch = Gtk.Switch(active=bool(before[key]), valign=Gtk.Align.CENTER)
                fields[key] = lambda s=switch: int(s.get_active())
                row(controls, title, switch)
        controls.add(label("EXTRA BUTTONS", "section"))
        mapping = before["buttons"]
        combos = {}
        grid = Gtk.Grid(column_spacing=16, row_spacing=8, column_homogeneous=True)
        controls.add(grid)
        for n, value in enumerate(mapping, 1):
            if n < 8 or value in (1, 3):
                continue
            combo = Gtk.ComboBoxText()
            for role in sorted({0, 2, 4, 5, 6, 7, 8, 9, n, value}):
                combo.append(str(role), ROLES.get(role, f"Button {role}"))
            combo.set_active_id(str(value))
            index = len(combos)
            combos[n] = combo
            line = box()
            line.add(label(f"Button {n}"))
            pack(line, combo)
            combo.get_accessible().set_name(f"Button {n}")
            grid.attach(line, index % 2, index // 2, 1, 1)
        if not combos:
            controls.add(label("No extra button slots reported."))
        controls.add(
            label(
                "Test before remapping. Some slots are unused. For keyboard shortcuts, open Apps & macros."
            )
        )

        def submit():
            after = {key: get() for key, get in fields.items()}
            buttons = list(mapping)
            for n, combo in combos.items():
                buttons[n - 1] = int(combo.get_active_id())
            after["buttons"] = tuple(buttons)
            if after == before:
                status.set_text("No changes to apply.")
                return
            changed = apply(mouse, device, before, after)
            try:
                keep = confirm()
            except Exception:
                restore(mouse, device, before, changed)
                raise
            if not keep:
                restore(mouse, device, before, changed)
            status.set_text(
                "Applied for this connection. Use Input Remapper presets for persistent shortcuts."
                if keep
                else "Previous settings restored."
            )
            render()

        actions.add(btn("Discard", render))
        pack(actions, btn("Apply for this connection", submit, "primary"))

    def confirm():
        dialog = Gtk.MessageDialog(
            transient_for=win,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text="Keep these mouse settings?",
        )
        dialog.add_button("Revert", Gtk.ResponseType.CANCEL)
        dialog.add_button("Keep", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        remaining = 15

        def countdown():
            nonlocal remaining
            if not remaining:
                dialog.response(Gtk.ResponseType.CANCEL)
            dialog.format_secondary_text(
                f"Reverting automatically in {remaining} seconds."
            )
            remaining -= 1
            return True

        countdown()
        timer = GLib.timeout_add_seconds(1, countdown)
        try:
            return dialog.run() == Gtk.ResponseType.OK
        finally:
            GLib.source_remove(timer)
            dialog.destroy()

    def refresh():
        previous = devices[select.get_active()] if select.get_active() >= 0 else None
        devices[:] = mice()
        select.remove_all()
        for mouse in devices:
            select.append_text(
                mouse.name
                if sum(m.name == mouse.name for m in devices) == 1
                else mouse.name + " · " + Path(mouse.node).name
            )
        if devices:
            select.set_active(devices.index(previous) if previous in devices else 0)
        else:
            render()
        select.set_sensitive(bool(devices))
        render_tools()
        render_sensor()
        ids = [
            item["id"] for item in inventory()["usb"] if item["id"].startswith("046d:")
        ]
        if ids:
            status.set_text(
                "Logitech USB   ·   "
                + ", ".join(ids)
                + "   ·   Receiver detection alone does not confirm a paired mouse or Solaar support."
            )
        else:
            status.set_text(
                "Refresh after connecting a device. Only the selected mouse is changed."
            )

    select.connect("changed", render)
    refresh()
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="action")
    installer = subs.add_parser("install")
    installer.add_argument("package", choices=TOOLS)
    installer.add_argument("--wait", action="store_true")
    args = parser.parse_args()
    if args.action:
        try:
            code = install(args.package)
            if code and args.wait:
                input("Press Enter to close.")
        except (EOFError, KeyboardInterrupt):
            code = 1
        raise SystemExit(code)
    gui()
