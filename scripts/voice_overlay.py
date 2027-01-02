#!/usr/bin/python3
"""Antshiv Voice. A transient X11 overlay with an isolated local CKE recorder."""

import argparse
import contextlib
import fcntl
import json
import math
import os
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
import uuid
from collections import deque
from pathlib import Path

import cairo
import dbus
import gi

for library, version in [
    ("Gtk", "3.0"),
    ("Gdk", "3.0"),
    ("GdkX11", "3.0"),
    ("Atspi", "2.0"),
    ("PangoCairo", "1.0"),
]:
    gi.require_version(library, version)
from gi.repository import Atspi, Gdk, GdkX11, GLib, Gtk, Pango, PangoCairo
from voice_agent import recording_level
from voice_picker import choices, whisper_available
from voice_ryzen import MODELS
from voice_split import OtherApplication, active_origin, overlay_socket
from voice_terminator_targets import (
    discover_terminals,
    foreground_prompt,
    local_agent_panes,
    local_agent_workspace,
    terminal_rows,
    workday_label,
)

HERE = Path(__file__).resolve().parent
KIT = Path(os.getenv("VOICE_HOME", "~/.local/share/linuxutilities/voice")).expanduser()
DEMO = "Run the receipt test again and compare the results with the last build."


def xdo(*args):
    return int(sp.check_output(["xdotool", *map(str, args)], timeout=2))


def accessibility_ready():
    """Probe the actual bus before calling AT-SPI, which can abort on a stale socket."""
    try:
        service = dbus.SessionBus().get_object("org.a11y.Bus", "/org/a11y/bus", introspect=False)
        address = service.GetAddress(dbus_interface="org.a11y.Bus", timeout=2)
        connection = dbus.bus.BusConnection(str(address))
        connection.close()
        return True
    except (dbus.DBusException, OSError, ValueError):
        return False


def focused_field(pid):
    """Only return a unique focused editable accessibility object. Never read its text."""
    if not accessibility_ready():
        return None  # Copy only. Never guess the destination.
    Atspi.set_timeout(180, 600)
    desktop = Atspi.get_desktop(0)
    nodes = [desktop.get_child_at_index(i) for i in range(desktop.get_child_count())]
    nodes = [n for n in nodes if n and n.get_process_id() == pid]
    deadline = time.monotonic() + 0.6
    for _ in range(450):
        if not nodes or time.monotonic() > deadline:
            break
        node = nodes.pop()
        if not node:
            continue
        flags = node.get_state_set()
        if flags.contains(Atspi.StateType.FOCUSED):
            if node.get_role() == Atspi.Role.PASSWORD_TEXT:
                raise PermissionError("Dictation disabled for password fields")
            if flags.contains(Atspi.StateType.EDITABLE) and node.get_editable_text_iface():
                return node
        if node.get_role() != Atspi.Role.APPLICATION and not flags.contains(Atspi.StateType.SHOWING):
            continue
        nodes.extend(node.get_child_at_index(i) for i in range(min(node.get_child_count(), 100)))
    return None


def route_destination(center, xid, uid):
    import workspace_live as live
    if not xid or not uid or xdo("getactivewindow") != center:
        raise RuntimeError("Workspace center lost focus. Select the pane again.")
    matches = [r for r in live.snapshot(center) if r["uid"] == uid and r["xid"] == xid and r["tab"]]
    if len(matches) != 1 or xdo("getactivewindow") != center:
        raise RuntimeError("Selected pane moved or closed. Select it again.")
    row = matches[0]
    live.visit(row, center, False)

    def focused():
        if xdo("getactivewindow") != xid:
            return False
        if "node" in row:
            row["node"].clear_cache()
            return row["node"].get_state_set().contains(Atspi.StateType.FOCUSED)
        try:
            return active_origin(xid) == uid
        except OtherApplication:
            from voice_send_pane import live_focus, DeliveryError
            try:
                return live_focus(xid) == uid
            except DeliveryError:
                return False
        except RuntimeError:
            return False

    if not live.wait_until(focused):
        raise RuntimeError("Cannot verify the selected pane. Nothing recorded.")
    target = Destination(xid, route=row)
    if not focused() or not target.pane or ("api" in row and target.pane != uid):
        raise RuntimeError("Select a local agent, shell or SSH prompt to dictate.")
    return target


class Destination:
    def __init__(self, xid, route=None):
        self.xid = xid
        self.pid = xdo("getwindowpid", xid)
        self.window = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(), xid)
        if not self.window or not self.current():
            raise RuntimeError("Focus the destination and try again")
        self.monitor = Gdk.Display.get_default().get_monitor_at_window(self.window)
        self.title = sp.check_output(
            ["xdotool", "getwindowname", str(xid)], text=True, timeout=2
        ).strip()
        self.label = self.title[:52] or "Desktop"
        self.pane = self.field = self.prompt = None
        self.bridge = False
        try:
            pane = active_origin(xid)
        except OtherApplication:
            pane = None
            if route and "api" in route:
                from voice_send_pane import live_focus
                pane = live_focus(xid)
                self.bridge = True
        self.terminal = bool(pane)
        if pane:
            role = workday_label(pane)
            self.label = "Terminator   /   " + (role or self.label[:32])
            workspace = local_agent_workspace(pane, foreground=True, identity=True)
            self.workspace = workspace
            self.prompt = None if workspace else foreground_prompt(pane)
            if workspace or self.prompt:
                self.pane = pane
                kind = self.prompt[0] if self.prompt else local_agent_panes().get(pane, "Agent")
                if route:
                    self.label = (f"W{route['workspace']} · T{route['window']} · "
                                  f"Tab {route['tab']} · Pane {route['number']} · {kind}")
                    self.terminal = False  # Keep the classic picker from changing destinations.
                else:
                    row = next(r for r in terminal_rows(discover_terminals()) if r[1] == pane)
                    self.label = f"Terminator   /   {role or row[3].split(':')[0]}   ·   {kind}"
        else:
            self.field = focused_field(self.pid)
            if self.field:
                self.caret = self.field.get_caret_offset()
                self.field_path = self.field.path
        self.action = (
            "Paste only"
            if self.prompt
            else "Send to agent"
            if self.pane
            else "Insert text"
            if self.field
            else "Copy only"
        )

    def current(self):
        return xdo("getactivewindow") == self.xid and xdo("getwindowpid", self.xid) == self.pid

    def bring_back(self):
        """Best effort only. Delivery still validates the original pane, agent or caret."""
        if self.window.is_destroyed() or xdo("getwindowpid", self.xid) != self.pid:
            return
        if not self.current():
            sp.run(["xdotool", "windowactivate", "--sync", str(self.xid)],
                   timeout=2, check=True)
        if self.pane and self.current():
            from voice_send_pane import live_api
            live_api(self.pid).Action(self.pane, "focus", self.xid, "", timeout=1)

    def deliver(self, path, *, tts=False):
        if not self.current():
            raise RuntimeError("Focus changed")
        text = path.read_text().strip()
        if not text:
            raise RuntimeError("Empty transcript")
        if self.pane:
            from voice_note import send_to_shell

            origin = active_origin
            if getattr(self, "bridge", False):
                from voice_send_pane import live_focus
                origin = live_focus
                os.environ["LINUXUTILS_BRIDGE_PANE"] = self.pane

            def check():
                if (
                    not self.current()
                    or origin(self.xid) != self.pane
                    or (self.prompt and foreground_prompt(self.pane) != self.prompt)
                    or local_agent_workspace(self.pane, foreground=True, identity=True) != self.workspace
                ):
                    raise RuntimeError("Agent changed")

            check()
            if self.prompt and any(
                ord(c) < 32 or 127 <= ord(c) <= 159 or c in "\u2028\u2029" for c in text
            ):
                raise RuntimeError("Shell paste requires one line")
            submit = self.workspace is not None
            os.environ["LINUXUTILS_OVERLAY_XID"] = str(self.xid)
            # Never echo the transcript or its return instructions into WM logs.
            with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink):
                send_to_shell(
                    text,
                    None,
                    None,
                    submit,
                    pane_id=self.pane,
                    read_reply=submit and tts,
                    review=lambda *_: submit,
                    verify_agent=check,
                    transcript_path=path,
                )
        elif self.field:

            def verify_field():
                node = focused_field(self.pid)
                if (
                    node != self.field
                    or node.path != self.field_path
                    or not self.current()
                    or node.get_n_selections()
                    or self.caret < 0
                    or node.get_caret_offset() != self.caret
                ):
                    raise RuntimeError("Field changed or selection active")

            verify_field()
            if "firefox" in Path(os.readlink(f"/proc/{self.pid}/exe")).name:
                from voice_paste import transfer

                def check_browser():
                    # Firefox can block synchronous accessibility RPCs during a paste.
                    if (
                        not self.current()
                        or sp.check_output(
                            ["xdotool", "getwindowname", str(self.xid)], text=True, timeout=1
                        ).strip()
                        != self.title
                    ):
                        raise RuntimeError("Browser focus changed")

                transfer(
                    self.xid,
                    text,
                    check_browser,
                    lambda: sp.run(["xdotool", "key", "--clearmodifiers", "ctrl+v"], check=True),
                    clipboard=True,
                )
            elif not self.field.insert_text(self.caret, text, len(text.encode())):
                raise RuntimeError("Field declined insertion")
        else:
            copy_transcript(text)


def copy_transcript(text):
    if not text.strip():
        raise ValueError("Empty transcript")
    sp.run(
        ["xclip", "-selection", "clipboard", "-in"],
        input=text, text=True, start_new_session=True,
        stdout=sp.DEVNULL, stderr=sp.DEVNULL, check=True, timeout=5,
    )
    notify("Transcript copied. Paste with Ctrl+V or Ctrl+Shift+V in a terminal.")


def recover_delivery(path):
    """Offer only this completed note. Never retype or resubmit on focus loss."""
    dialog = Gtk.MessageDialog(
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.NONE,
        text="Dictation saved. Check the destination before pasting.",
    )
    dialog.set_title("Antshiv Voice · Recover dictation")
    dialog.set_focus_on_map(False)
    dialog.add_button("Close", Gtk.ResponseType.CANCEL)
    dialog.add_button("Copy transcript", Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    try:
        stamp = time.strftime("%H:%M:%S", time.localtime(path.stat().st_mtime))
        dialog.format_secondary_text(
            f"Recorded at {stamp}. Delivery could not be confirmed. "
            "Copying replaces the clipboard without sending anything.\n\n" + str(path)
        )
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            copy_transcript(path.read_text(encoding="utf-8").rstrip("\r\n"))
    except (OSError, ValueError, sp.SubprocessError):
        notify(f"Could not copy. Saved transcript in {path}")
    finally:
        dialog.destroy()


def notify(message):
    sp.run(["notify-send", "Antshiv Voice", message], check=False)


def box(c, x, y, w, h, r):
    c.new_sub_path()
    for i, (a, b) in enumerate(
        ((x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r))
    ):
        c.arc(a, b, r, (i - 1) * math.pi / 2, i * math.pi / 2)
    c.close_path()


def asr_choices():
    import voice_native
    rows = [row for row in choices(True) if row[0] != "n"]
    if not whisper_available():
        rows = [row for row in rows if row[0] not in ("", "b")]
    pos = 1 if rows and rows[0][0] not in MODELS else 0
    active = voice_native.selection()
    rows[pos:pos] = active
    from engine_deploy import preference
    route = preference()
    if route.get("node"):
        rows.insert(0, ("native:@" + route["node"] + "/" + route["name"],
                        route["node"] + " · " + route["title"], "Batch"))
    elif route and active and active[0][0] == "native:" + route["name"]:
        rows.insert(0, rows.pop(pos))
    return rows


def model_label(row):
    key, name, mode = row
    location = "Remote" if key.startswith("native:@") else "Ryzen SSH" if key in MODELS else "Local"
    return f"{name}  ·  {location}" + (" batch" if mode == "Batch" else "")


def paint(c, label, status, phrase, action, bars, panel):
    def text(x, y, s, size=16, width=680, bold=False, muted=False, lines=1, brand=False):
        layout = PangoCairo.create_layout(c)
        font = Pango.FontDescription(
            "Oswald SemiBold" if brand else "DejaVu Sans Bold" if bold else "DejaVu Sans"
        )
        font.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(font)
        layout.set_width(width * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(-lines)
        layout.set_text(s, -1)
        c.set_source_rgb(*((0.64, 0.76, 0.88) if muted else (0.95, 0.98, 1)))
        c.move_to(x, y)
        PangoCairo.show_layout(c, layout)

    def spectrum(a):
        g = cairo.LinearGradient(0, 0, 760, 0)
        for offset, rgb in [(0, (0.16, 1, 0.94)), (0.5, (0.28, 0.63, 1)), (1, (0.86, 0.48, 1))]:
            g.add_color_stop_rgba(offset, *rgb, a)
        return g

    for i in range(24, 0, -2):
        box(c, -i, -i, 760 + 2 * i, 400 + 2 * i, 30 + i)
        c.set_source(spectrum(0.006))
        c.fill()
    box(c, 0, 0, 760, 400, 28)
    bg = cairo.LinearGradient(0, 0, 760, 400)
    bg.add_color_stop_rgba(0, 0.035, 0.12, 0.19, 0.97)
    bg.add_color_stop_rgba(0.52, 0.052, 0.083, 0.16, 0.96)
    bg.add_color_stop_rgba(1, 0.14, 0.086, 0.225, 0.97)
    c.set_source(bg)
    c.fill_preserve()
    c.set_source(spectrum(0.84))
    c.set_line_width(1.5)
    c.stroke()
    for y in (68, 328):
        c.set_source_rgba(0.74, 0.85, 1, 0.19)
        c.rectangle(30, y, 700, 1)
        c.fill()
    c.set_source_rgb(0.94, 0.99, 1)
    for point in [(31, 49), (50, 16), (70, 49), (50, 36), (43, 42), (50, 29), (39, 49)]:
        c.line_to(*point)
    c.close_path()
    c.fill()
    text(82, 13, "ANTSHIV VOICE", 24, 191, brand=True)
    text(293, 24, "CKE   /   " + model_label(panel.models[panel.model]), 14, 275, muted=True)
    c.set_source_rgb(*((0.1, 0.94, 0.7) if status == "Listening" else (1, 0.74, 0.3)))
    c.arc(587, 35, 5, 0, math.tau)
    c.fill()
    drafting = status == "Listening" and panel.models[panel.model][0] == ""
    text(603, 24, "Live draft" if drafting else status, 17, 135)
    show_tts = panel.tts_available and status != "Models"
    if show_tts:
        box(c, 550, 78, 176, 34, 10)
        c.set_source_rgba(*((0.08, 0.82, 0.58, 0.38) if panel.tts else (0.42, 0.55, 0.76, 0.25)))
        c.fill()
        text(569, 85, "F3   TTS   " + ("ON" if panel.tts else "OFF"), 16, 151, bold=True)
    if status == "Models":
        text(34, 80, "Select speech recognition    ·    ↑ ↓ to browse", 17, 680, True)
        first = max(0, panel.choice - 4)
        for j, (key, name, mode) in enumerate(panel.models[first : first + 5]):
            y = 114 + j * 35
            selected = first + j == panel.choice
            if selected:
                box(c, 28, y - 4, 704, 32, 9)
                c.set_source_rgba(0.22, 0.78, 0.96, 0.19)
                c.fill()
            text(43, y, "A" if key.startswith("native:") else key.upper() or "W", 16, 34, True)
            text(90, y, name, 17, 380, selected)
            text(464, y, "Remote" if key.startswith("native:@") else "Ryzen  /  SSH" if key in MODELS else "Local CPU", 16, 155, muted=True)
            text(627, y, "Batch" if mode == "Batch" else "Live", 16, 92)
        remote = panel.models[panel.choice][0] in MODELS
        text(
            35,
            298,
            "Continuous English dictation · Local · 15 minute limit" if panel.models[panel.choice][2] == "Continuous"
            else "Audio goes to the selected computer over SSH." if panel.models[panel.choice][0].startswith("native:@")
            else "Short English notes only. Audio stays on this computer." if panel.models[panel.choice][0].startswith("native:")
            else "New audio goes to Ryzen over SSH." if remote else "New audio stays on this computer.",
            16,
            690,
        )
        action = "Start fresh" if panel.target else "Preview"
    elif status == "Review":
        text(34, 83, label, 16, 322 if show_tts else 490, muted=True)
        text(368 if show_tts else 534, 83, f"{len(phrase.split())} words  ·  Final", 15, 185, muted=True)
        layout = PangoCairo.create_layout(c)
        layout.set_font_description(Pango.FontDescription("DejaVu Sans 15"))
        layout.set_width(680 * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_spacing(5 * Pango.SCALE)
        layout.set_text(phrase, -1)
        panel.max_scroll = max(0, layout.get_pixel_size()[1] - 194)
        panel.scroll = min(panel.max_scroll, max(0, panel.scroll))
        c.save()
        c.rectangle(32, 119, 696, 194)
        c.clip()
        c.set_source_rgb(0.94, 0.98, 1)
        c.move_to(33, 119 - panel.scroll)
        PangoCairo.show_layout(c, layout)
        c.restore()
        if panel.max_scroll:
            box(c, 728, 119 + 144 * panel.scroll / panel.max_scroll, 4, 50, 2)
            c.set_source(spectrum(0.85))
            c.fill()
    else:
        text(34, 86, label, 18, 295)
        box(c, 340, 78, 196, 34, 10)
        c.set_source_rgba(0.16, 0.77, 0.97, 0.23)
        c.fill()
        text(353, 85, "Start + V   Minimize", 15, 180, bold=True)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        for width, alpha in ((17, 0.055), (10, 0.13), (4.5, 1)):
            c.set_source(spectrum(alpha))
            c.set_line_width(width)
            for i, b in enumerate(bars):
                x = 38 + i * 7.2
                h = 1 + 42 * b
                c.move_to(x, 175 - h)
                c.line_to(x, 175 + h)
            c.stroke()
        text(33, 237, phrase, 22, 693, lines=3)
    for x, key, title in [(33, "Enter", action), (305, "Esc", "Cancel")]:
        box(c, x, 349, 64, 31, 7)
        c.set_line_width(1)
        c.set_source_rgba(0.7, 0.85, 1, 0.52)
        c.stroke()
        text(x + (10 if key == "Enter" else 17), 355, key, 15, bold=True)
        text(x + 76, 354, title, 17)
    if status == "Review":
        text(
            458,
            355,
            "Ctrl+C  Copy   ·   ↑ ↓  Scroll" if panel.target else "Final transcript",
            16,
            272,
            muted=True,
        )
    elif status == "Models":
        text(458, 355, "Enter starts a new take", 16, 270, muted=True)
    elif status != "Finishing":
        text(
            458,
            355,
            "Tab  Review    F1  ASR" + ("   F2  CLI" if panel.target and panel.target.terminal else ""),
            15,
            290,
            muted=True,
        )
    else:
        text(458, 355, "Completing transcript…", 15, 285, muted=True)


class Overlay:
    def __init__(self, target):
        self.target = target
        self.tts_available = target is None or bool(target.pane and target.workspace is not None)
        self.tts = False
        self.models = asr_choices()
        self.model = self.choice = self.scroll = self.max_scroll = 0
        self.review = False
        self.review_confirm = False
        self.selecting = False
        self.display = Gdk.Display.get_default()
        self.seat = self.display.get_default_seat()
        self.windows = []
        self.compact = False
        self.drag = None
        self.minimize_key = None
        self.badge = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.badge.set_title("Antshiv Voice • recording bar")
        self.badge.set_accept_focus(False)
        self.badge.set_keep_above(True)
        self.badge.set_default_size(320, 50)
        self.badge.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                              | Gdk.EventMask.BUTTON1_MOTION_MASK)
        self.badge.connect("draw", self.draw_badge)
        self.badge.connect("button-press-event", self.move_badge)
        self.badge.connect("motion-notify-event", self.move_badge)
        self.badge.connect("button-release-event", self.move_badge)
        self.bars = deque([0.0] * 96, maxlen=96)
        self.status = "Preparing" if target else "Preview"
        self.phrase = "Starting the local microphone…" if target else DEMO
        self.worker = None
        self.result = None
        self.cancelled = False
        self.held = False
        self.started = time.monotonic()
        monitor = (
            target.monitor
            if target
            else self.display.get_primary_monitor() or self.display.get_monitor(0)
        )
        area = monitor.get_workarea()
        self.badge.move(area.x + area.width - 338, area.y + area.height - 68)
        screen = Gdk.Screen.get_default()
        alpha = screen.is_composited() and screen.get_rgba_visual()
        for i in range(self.display.get_n_monitors()):
            m = self.display.get_monitor(i)
            g = m.get_geometry()
            main = m == monitor
            if not main and not alpha:
                continue
            w = Gtk.Window(type=Gtk.WindowType.POPUP)
            w.set_accept_focus(False)
            w.set_app_paintable(True)
            w.set_keep_above(True)
            if alpha:
                w.set_visual(alpha)
            width, height = (g.width, g.height) if alpha else (min(g.width, 820), min(g.height, 460))
            w.move(g.x + (g.width - width) // 2, g.y + (g.height - height) // 2)
            w.set_default_size(width, height)
            w.connect("draw", self.draw, main)
            w.connect("key-press-event", self.key)
            w.connect("key-release-event", self.key)
            w.connect("grab-broken-event", self.grab_broken)
            if main:
                self.card = w
                w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
                w.connect("button-press-event", self.card_click)
            self.windows.append(w)
            w.show_all()
        self.grab_keyboard()
        GLib.timeout_add(33, self.tick)

    def grab_keyboard(self):
        self.display.sync()
        result = self.seat.grab(
            self.card.get_window(), Gdk.SeatCapabilities.KEYBOARD, False, None, None, None, None
        )
        if result != Gdk.GrabStatus.SUCCESS:
            raise RuntimeError("Keyboard busy. Try again after releasing Super.")

    def grab_broken(self, window, event):
        if event.keyboard and not self.compact:
            self.cancel()
        return False

    def card_click(self, window, event):
        a = window.get_allocation()
        scale = min(1.12, a.width / 820, a.height / 460)
        x = (event.x - a.width / 2) / scale + 380
        y = (event.y - a.height / 2) / scale + 200
        if event.button == 1 and 340 <= x <= 536 and 78 <= y <= 112:
            self.minimize()
        return True

    def draw_badge(self, window, c):
        c.set_source_rgb(.04, .09, .16)
        c.paint()
        c.set_source_rgb(.35, .93, .83)
        for x in (13, 19):
            for y in (19, 25, 31):
                c.arc(x, y, 1.6, 0, math.tau)
                c.fill()
        elapsed = int(time.monotonic() - self.started)
        label = "REC" if self.status == "Listening" else self.status
        c.select_font_face("DejaVu Sans", 0, 1)
        c.set_font_size(15)
        c.move_to(33, 31)
        c.show_text(f"REC {elapsed//60:02}:{elapsed%60:02}" if label == "REC" else label)
        c.set_source_rgb(.95, .98, 1)
        c.move_to(156, 31)
        c.show_text("Start + V  Restore")
        return True

    def move_badge(self, window, event):
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 1:
            self.drag = (event.x_root, event.y_root, *window.get_position())
            self.moved = False
        elif self.drag:
            x, y, left, top = self.drag
            dx, dy = int(event.x_root - x), int(event.y_root - y)
            if max(abs(dx), abs(dy)) >= 4:
                self.moved = True
                area = self.display.get_monitor_at_point(int(event.x_root), int(event.y_root)).get_workarea()
                window.move(max(area.x, min(left + dx, area.x + area.width - 320)),
                            max(area.y, min(top + dy, area.y + area.height - 50)))
            if event.type == Gdk.EventType.BUTTON_RELEASE:
                self.drag = None
                if not self.moved:
                    self.restore()
        return True

    def minimize(self):
        if self.compact or self.status not in ("Preparing", "Listening", "Preview"):
            return
        # Start before releasing focus, even if the first timer tick hasn't run.
        if self.target and self.worker is None:
            self.tick()
            if self.cancelled:
                return
        self.compact = True
        self.minimize_key = None
        self.held = False
        self.seat.ungrab()
        for w in self.windows:
            w.hide()
        self.badge.show_all()

    def restore(self):
        if not self.compact or self.cancelled:
            return
        if self.target:
            # A missing bridge or closed window must never lose a recording.
            with contextlib.suppress(Exception):
                self.target.bring_back()
        for w in self.windows:
            w.show_all()
        try:
            self.grab_keyboard()
        except RuntimeError:
            for w in self.windows:
                w.hide()
            notify("Release the keys and click the voice bar to restore your take.")
            return
        self.badge.hide()
        self.drag = None
        self.compact = False
        self.card.queue_draw()

    def draw(self, window, c, main):
        c.set_operator(cairo.OPERATOR_SOURCE)
        c.set_source_rgba(0.014, 0.026, 0.066, 0.62)
        c.paint()
        if main:
            c.set_operator(cairo.OPERATOR_OVER)
            a = window.get_allocation()
            c.translate(a.width / 2, a.height / 2)
            scale = min(1.12, a.width / 820, a.height / 460)
            c.scale(scale, scale)
            c.translate(-380, -200)
            label = (
                self.target.label
                if self.target
                else "Terminator   /   Shell 4   ·   Demo microphone off"
            )
            action = self.target.action if self.target else "Close preview"
            paint(
                c,
                label,
                self.status,
                self.phrase,
                action if self.status != "Finishing" else "Please wait",
                self.bars,
                self,
            )
        return True

    def start(self):
        if not self.target.current():
            raise RuntimeError("Destination changed")
        self.record_limit = 900
        key = self.models[self.model][0]
        if key.startswith("native:"):
            import voice_native
            self.record_limit = voice_native.duration_limit(key.removeprefix("native:"), live=True)
        stem = "overlay_" + uuid.uuid4().hex[:12]
        command = [
            sys.executable,
            str(HERE / "voice_note.py"),
            "--overlay-record",
            "--native-asr" if self.models[self.model][0].startswith("native:") else "--overlay-model",
            self.models[self.model][0].removeprefix("native:"),
            "--allow-default-mic",
            "--name",
            stem,
            "--max-seconds",
            str(self.record_limit + 1 if self.record_limit < 900 else 900),
        ]
        from voice_route import preferred_mic
        mic = preferred_mic()
        if mic:
            command.extend(["--mic-target", mic])
        if (KIT / "ready").is_file():
            command.extend(["--cke", str(KIT / "cke"), "--run-dir", str(KIT / "run")])
        self.worker = sp.Popen(command, stdin=sp.PIPE, stdout=sp.DEVNULL, start_new_session=True)
        self.folder = Path.home() / "VoiceNotes" / f"{stem}_{self.worker.pid}"

    def key(self, window, event):
        pressed = event.type == Gdk.EventType.KEY_PRESS
        key = event.keyval
        if getattr(self, "compact", False):
            return True
        if pressed and (key == Gdk.KEY_F4 or (
            key in (Gdk.KEY_v, Gdk.KEY_V) and event.state & (Gdk.ModifierType.MOD4_MASK | Gdk.ModifierType.SUPER_MASK)
        )):
            self.minimize_key = key
            return True
        if not pressed and key == getattr(self, "minimize_key", None):
            self.minimize_key = None
            self.minimize()
            return True
        enter = key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
        if key == Gdk.KEY_F3 and self.tts_available and self.status in (
            "Preparing", "Listening", "Review", "Preview"
        ):
            if not pressed:
                self.tts = not self.tts
                self.card.queue_draw()
            return True
        if key == Gdk.KEY_Escape:
            return self.cancel()
        if key == Gdk.KEY_F1 and pressed and self.status in ("Preparing", "Listening", "Preview"):
            self.status = "Models"
            self.choice = self.model
            self.started = time.monotonic()
            self.stop_worker()
            self.worker = None
            self.card.queue_draw()
            return True
        if self.status == "Models":
            if enter:
                if pressed:
                    self.selecting = True
                elif self.selecting:
                    self.model = self.choice
                    self.status = "Preparing" if self.target else "Preview"
                    self.started = time.monotonic()
                    self.phrase = "Starting the microphone…" if self.target else DEMO
                    self.bars = deque([0.0] * 96, maxlen=96)
                    self.held = self.selecting = False
            elif pressed and key in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.choice = (self.choice + (-1 if key == Gdk.KEY_Up else 1)) % len(self.models)
            elif pressed:
                for i, row in enumerate(self.models):
                    if chr(Gdk.keyval_to_unicode(key)).lower() == ("a" if row[0].startswith("native:") else row[0] or "w"):
                        self.choice = i
            self.card.queue_draw()
            return True
        if self.status == "Review":
            if (self.target and key in (Gdk.KEY_c, Gdk.KEY_C)
                    and event.state & Gdk.ModifierType.CONTROL_MASK):
                if pressed:
                    try:
                        copy_transcript(self.phrase)
                    except (OSError, ValueError, sp.SubprocessError):
                        notify("Clipboard unavailable. Your transcript is still saved.")
                    else:
                        return self.cancel()  # Close without any automatic delivery.
                return True
            if pressed:
                self.scroll = {
                    Gdk.KEY_Up: self.scroll - 32,
                    Gdk.KEY_Down: self.scroll + 32,
                    Gdk.KEY_Page_Up: self.scroll - 160,
                    Gdk.KEY_Page_Down: self.scroll + 160,
                    Gdk.KEY_Home: 0,
                    Gdk.KEY_End: self.max_scroll,
                }.get(key, self.scroll)
                self.card.queue_draw()
                if enter:
                    self.review_confirm = True
            elif enter and self.review_confirm:
                self.result = self.folder / "transcript.txt" if self.target else None
                Gtk.main_quit()
            return True
        if key == Gdk.KEY_Tab and self.status == "Preview" and pressed:
            self.status = "Review"
            self.card.queue_draw()
            return True
        if event.keyval == Gdk.KEY_F2 and self.target and self.target.terminal:
            self.classic = True
            return self.cancel()
        if enter or key == Gdk.KEY_Tab:
            self.held = pressed
            if self.held and self.status == "Listening":
                self.finish_recording(review=key == Gdk.KEY_Tab)
            elif not self.held and self.status == "Preview":
                self.cancel()
        return True

    def finish_recording(self, *, review):
        self.review = review
        self.status = "Finishing"
        now = time.monotonic()
        # A long full-file decode can outlast the old fixed cutoff.
        self.deadline = now + max(180, 3 * (now - self.started) + 150)
        try:
            self.worker.stdin.write(b"\n")
            self.worker.stdin.close()
        except OSError:
            self.cancel()

    def cancel(self):
        self.cancelled = True
        self.result = None
        if Gtk.main_level():
            Gtk.main_quit()
        return False

    def tick(self):
        if self.cancelled:
            return False
        try:
            now = time.monotonic()
            if self.status in ("Models", "Review"):
                if now - self.started > 600:
                    return self.cancel()
                return True
            if not self.target:
                x = (now - self.started) * 6
                self.bars.extend(
                    0.07 + abs(math.sin(i * 0.46 + x) * math.sin(i * 0.114 + x * 0.2)) * 0.88
                    for i in range(96)
                )
            else:
                if self.worker is None:
                    self.start()
                if self.status == "Listening" and now - self.started >= getattr(self, "record_limit", 900):
                    # A long reading may reach the recorder limit while hidden.
                    # Finalize for review only, without stealing focus or sending.
                    self.finish_recording(review=True)
                    if self.cancelled:
                        return False
                exit_code = self.worker.poll()
                if exit_code is not None:
                    if exit_code or self.status != "Finishing":
                        raise RuntimeError(
                            "Recording stopped. Nothing sent. Check the microphone and CKE model."
                        )
                    if not self.held:
                        if self.review:
                            self.phrase = (self.folder / "transcript.txt").read_text().strip()
                            if not self.phrase:
                                raise RuntimeError("Empty transcript")
                            self.status = "Review"
                            self.started = now
                            self.card.queue_draw()
                            if getattr(self, "compact", False):
                                self.badge.queue_draw()
                                notify("Recording limit reached. Start + V to review. Nothing sent.")
                            return True
                        self.result = self.folder / "transcript.txt"
                        Gtk.main_quit()
                        return False
                if now > getattr(
                    self, "deadline", self.started + (30 if self.status == "Preparing" else 910)
                ):
                    raise RuntimeError("Timed out. Nothing sent.")
                audio = self.folder / "recording.wav"
                level = recording_level(audio)
                if level and self.status == "Preparing":
                    self.status = "Listening"
                    self.phrase = ("Speak now…  " + str(self.record_limit) + "s limit  ·  auto review"
                                   if getattr(self, "record_limit", 900) < 900 else "Speak now…")
                self.bars.append(
                    min(1, math.sqrt(level[0] * 5)) if level and self.status == "Listening" else 0
                )
                if now >= getattr(self, "next_preview", 0):
                    self.next_preview = now + 0.18
                    for file in self.folder.glob("voice-live-*/preview.json"):
                        try:
                            words = " ".join(json.loads(file.read_text())["text"].split())
                            if words:
                                self.phrase = ("…" if len(words) > 142 else "") + words[-142:]
                        except (OSError, ValueError, KeyError):
                            pass
            if getattr(self, "compact", False):
                if now >= getattr(self, "next_badge", 0):
                    self.next_badge = now + .5
                    self.badge.queue_draw()
            else:
                self.card.queue_draw()
            return True
        except Exception as exc:
            self.error = str(exc)
            return self.cancel()

    def close(self):
        if not self.compact:
            self.seat.ungrab()
        self.badge.destroy()
        for w in self.windows:
            w.destroy()
        self.display.sync()
        self.stop_worker()

    def stop_worker(self):
        if self.worker and self.worker.poll() is None:
            self.worker.send_signal(signal.SIGINT)
            with contextlib.suppress(BrokenPipeError):
                self.worker.stdin.close()
            try:
                self.worker.wait(timeout=5)
            except sp.TimeoutExpired:
                self.worker.kill()
                self.worker.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["doctor", "preview", "overlay"])
    parser.add_argument("--active-window", type=int)
    parser.add_argument("--from-center", type=int)
    parser.add_argument("--route-uid")
    args = parser.parse_args()
    if args.mode == "doctor":
        checks = {tool: bool(shutil.which(tool)) for tool in ("xdotool", "pw-record", "notify-send")}
        checks.update(
            X11=isinstance(Gdk.Display.get_default(), GdkX11.X11Display), Whisper=whisper_available()
        )
        checks["Accessibility"] = accessibility_ready()
        if not checks["Accessibility"]:
            print("Copy only outside terminals. Restore with systemctl --user restart at-spi-dbus-bus.service")
        for name, ready in checks.items():
            print(name, "ready" if ready else "missing")
        return int(not all(checks.values()))
    if not isinstance(Gdk.Display.get_default(), GdkX11.X11Display):
        raise RuntimeError("Requires an X11 desktop")
    root = Path(GLib.get_user_runtime_dir())
    with (root / "cke-voice-overlay.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # A break timer may hold a shared lock for a moment while polling.
            time.sleep(0.01)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
        target = None
        if args.mode == "overlay":
            from engine_deploy import ensure_preferred
            ensure_preferred()
            if not whisper_available() and not any(key not in MODELS for key, _, _ in asr_choices()):
                import native_engines
                packages, active, _ = native_engines.discover()
                if not active and any(p.name == "cke-whisper" and p.usable for p in packages):
                    native_engines.command("start", "cke-whisper", native_engines.PORT)
                else:
                    raise RuntimeError("Open AI Engine Manager to start a compatible speech worker.")
            if args.from_center:
                target = route_destination(args.from_center, args.active_window, args.route_uid)
            else:
                target = Destination(args.active_window or xdo("getactivewindow"))
        overlay = Overlay(target)
        for sig in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, overlay.cancel)
        # Only the instance holding the overlay lock owns the restore endpoint.
        endpoint = Path(overlay_socket())
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as listener:
            def request_restore(*_):
                if listener.recv(32) == b"restore":
                    overlay.restore()
                return True

            endpoint.unlink(missing_ok=True)
            try:
                listener.bind(str(endpoint))
                watch = GLib.io_add_watch(listener.fileno(), GLib.PRIORITY_DEFAULT,
                                          GLib.IO_IN, request_restore)
                try:
                    Gtk.main()
                finally:
                    GLib.source_remove(watch)
            finally:
                endpoint.unlink(missing_ok=True)
                overlay.close()
        path = overlay.result
        if getattr(overlay, "error", None):
            raise RuntimeError(overlay.error)
        # Keep the overlay lock through the focus-sensitive transcript handoff.
        if path:
            try:
                target.deliver(path, tts=overlay.tts)
            except Exception:
                # A recovery dialog must not block a subsequent Super+V recording.
                fcntl.flock(lock, fcntl.LOCK_UN)
                recover_delivery(path)
                return 1
    if getattr(overlay, "classic", False) and target.current():
        os.execv(
            sys.executable,
            [
                sys.executable,
                str(HERE / "voice_split.py"),
                "--classic",
                "--active-window",
                str(target.xid),
            ],
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(error, file=sys.stderr)
        notify(str(error))
        sys.exit(1)
