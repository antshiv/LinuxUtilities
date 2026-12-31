#!/usr/bin/env python3
"""Paste a confirmed draft into one verified Terminator pane on X11."""

import argparse
import os
import dbus
import re
import subprocess
import time

from voice_paste import transfer
from voice_terminator_targets import discover_terminals, terminal_rows


MAX_BYTES = 4096
WINDOW_ID = re.compile(r"0x[0-9a-fA-F]+")


class DeliveryError(RuntimeError):
    pass


def _run(*args, timeout=5):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=True)
    return result.stdout.strip()


def _api_for(terminal_id):
    bus = dbus.SessionBus()
    matches = []
    for name in bus.list_names():
        if not name.startswith("net.tenshu.Terminator"):
            continue
        api = dbus.Interface(bus.get_object(name, "/net/tenshu/Terminator2"), name)
        if terminal_id in {str(item) for item in api.get_terminals()}:
            matches.append(api)
    if len(matches) != 1:
        raise DeliveryError("Target pane is unavailable or ambiguous")
    return matches[0]


def _x11_windows():
    rows = []
    for line in _run("wmctrl", "-lx").splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 3 and WINDOW_ID.fullmatch(fields[0]) and "terminator" in fields[2].lower():
            rows.append(fields[0])
    return rows


def _active_window():
    return int(_run("xdotool", "getactivewindow"))


def _focus_window(window_id):
    _run("wmctrl", "-ia", window_id)
    _run("xdotool", "windowactivate", "--sync", window_id)
    try:
        _run("xdotool", "windowfocus", "--sync", window_id)
    except subprocess.CalledProcessError:
        if _active_window() != int(window_id, 16):
            raise
    if _active_window() != int(window_id, 16):
        raise DeliveryError("Window focus did not match the selected Terminator window")


def _focused_in_window(api, window_uuid):
    focused = str(api.get_focused_terminal() or "")
    if focused and focused in {str(item) for item in api.get_terminals()}:
        if str(api.get_window(focused)) == window_uuid:
            return focused
    return None


def _stable_focused_in_window(api, window_uuid, window_id):
    # X11 activation can complete before Terminator updates its D-Bus focus.
    time.sleep(0.18)
    if _active_window() != int(window_id, 16):
        return None
    first = _focused_in_window(api, window_uuid)
    time.sleep(0.08)
    if (_active_window() == int(window_id, 16) and first and
            _focused_in_window(api, window_uuid) == first):
        return first
    return None


def resolve_target(window_number, shell_number, terminals=None):
    rows = terminal_rows(discover_terminals() if terminals is None else terminals)
    selected = [row for row in rows if row[2] == f"Window {window_number}" and
                row[3].startswith(f"Shell {shell_number}:")]
    if len(selected) != 1:
        raise DeliveryError("Selected window and shell do not exist")
    return selected[0]


def live_api(pid):
    """Connect only to the pane bridge owned by the original process."""
    bus = dbus.SessionBus()
    iface = "org.linuxutilities.Panes"
    name = bus.get_name_owner(f"{iface}.p{pid}")
    daemon = dbus.Interface(bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus"), "org.freedesktop.DBus")
    if int(daemon.GetConnectionUnixProcessID(name)) != pid:
        raise DeliveryError("Terminator bridge owner changed")
    return dbus.Interface(bus.get_object(name, "/Panes"), iface)


def live_focus(xid):
    """Exact split focus for independent Terminator processes without remotinator."""
    import json
    if _active_window() != int(xid):
        raise DeliveryError("Destination window changed")
    pid = int(_run("xdotool", "getwindowpid", str(xid)))
    api = live_api(pid)
    matches = [r["uid"] for r in json.loads(api.List(timeout=1))
               if r["xid"] == int(xid) and r.get("focused")]
    if len(matches) != 1 or _active_window() != int(xid):
        raise DeliveryError("Cannot verify split focus. Start a new Terminator process.")
    return matches[0]


def resolve_pane_id(pane_id, terminals=None):
    if not re.fullmatch(r"urn:uuid:[0-9a-fA-F-]{36}", pane_id):
        raise DeliveryError("Pane ID must be a Terminator UUID from --list-panes")
    locked = os.getenv("LINUXUTILS_OVERLAY_XID")
    if locked and os.getenv("LINUXUTILS_BRIDGE_PANE") == pane_id and terminals is None:
        if live_focus(locked) != pane_id:
            raise DeliveryError("Selected split changed")
        return (locked, pane_id, "Terminator", "Selected pane")
    rows = terminal_rows(discover_terminals() if terminals is None else terminals)
    selected = [row for row in rows if row[1] == pane_id]
    if len(selected) != 1:
        raise DeliveryError("Selected pane is unavailable or ambiguous")
    return selected[0]


def _verify_owner(xid, terminal_id):
    # get_focused_terminal() returns last_focused_term even on inactive processes.
    pid = int(_run("xdotool", "getwindowpid", xid))
    bus = dbus.SessionBus()
    daemon = dbus.Interface(bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus"), "org.freedesktop.DBus")
    for name in bus.list_names():
        if (name.startswith("net.tenshu.Terminator") and
                int(daemon.GetConnectionUnixProcessID(name)) == pid):
            api = dbus.Interface(bus.get_object(name, "/net/tenshu/Terminator2"), name)
            if terminal_id in {str(item) for item in api.get_terminals()}:
                return
    raise DeliveryError("Original window no longer owns the selected pane")


def _require_focus(api, window_uuid, window_id, terminal_id):
    if (_active_window() != int(window_id, 16) or
            _focused_in_window(api, window_uuid) != terminal_id):
        raise DeliveryError("Pane focus changed. Inspect the prompt before retrying.")


def focus_target(target):
    window_uuid, terminal_id, _, label = target
    api = _api_for(terminal_id)
    if terminal_id not in {str(item) for item in api.get_terminals()} or str(api.get_window(terminal_id)) != window_uuid:
        raise DeliveryError("Target pane changed before delivery")
    from terminatorlib.config import Config
    if Config()["keybindings"]["cycle_next"] != "<Control>Tab":
        raise DeliveryError("Terminator's next-pane shortcut is not Ctrl+Tab")

    # The D-Bus window identifier is not an X11 XID. Match by activating each
    # Terminator X11 window and checking the UUID of its focused pane.
    origin = os.environ.get("LINUXUTILS_VOICE_XID")
    matches = []
    if origin:
        window_id = hex(int(origin))
        _verify_owner(window_id, terminal_id)
        _focus_window(window_id)
        for _ in range(3):
            if _stable_focused_in_window(api, window_uuid, window_id):
                matches.append(window_id)
                break
    for attempt in range(0 if origin else 2):
        matches = []
        for window_id in _x11_windows():
            try:
                _focus_window(window_id)
            except subprocess.CalledProcessError:
                # A window can close between wmctrl's snapshot and activation.
                continue
            if _stable_focused_in_window(api, window_uuid, window_id):
                matches.append(window_id)
        if matches:
            break
        if attempt == 0:
            time.sleep(0.1)
    if len(matches) != 1:
        raise DeliveryError("Could not uniquely map the target window to an X11 window")
    window_id = matches[0]
    if not origin:
        _focus_window(window_id)

    # Terminator's default cycle_next binding is Ctrl+Tab. Refuse to send if
    # the configured binding differs or the focused UUID never becomes exact.
    count = sum(1 for row in terminal_rows(discover_terminals()) if row[0] == window_uuid)
    # Ctrl+Tab cycles visible splits only. A repeated pane means we have
    # exhausted this tab, including the common case of a single-shell tab.
    seen = set()
    visited_tabs = set()
    for _ in range(2 * count + 1):
        if _active_window() != int(window_id, 16):
            raise DeliveryError("Window focus changed during pane selection")
        focused = _focused_in_window(api, window_uuid)
        if focused == terminal_id:
            break
        if not focused:
            raise DeliveryError("No focused pane in the requested window")
        if focused in seen:
            if focused in visited_tabs or Config()["keybindings"]["next_tab"] != "<Control>Page_Down":
                raise DeliveryError("Could not reach the requested tab")
            visited_tabs.update(seen)
            seen.clear()
            key = "ctrl+Page_Down"
        else:
            seen.add(focused)
            key = "ctrl+Tab"
        _run("xdotool", "key", "--clearmodifiers", key)
        if origin:
            # A delayed D-Bus update must not be mistaken for a completed tab cycle.
            for _ in range(12):
                time.sleep(.05)
                if _active_window() != int(window_id, 16):
                    raise DeliveryError("Focus changed while switching panes")
                current = _focused_in_window(api, window_uuid)
                if current and current != focused:
                    break
        else:
            time.sleep(0.15)
    else:
        raise DeliveryError("Could not focus the exact requested pane")

    if _active_window() != int(window_id, 16) or _focused_in_window(api, window_uuid) != terminal_id:
        raise DeliveryError("Pane focus changed before typing")
    return window_id, api


def send_to_pane(target, message, *, submit=False, verify_agent=None):
    if not message or len(message.encode("utf-8")) > MAX_BYTES or any(
            ord(c) < 32 or 127 <= ord(c) <= 159 for c in message):
        raise DeliveryError("Message must be one line of 1 to 4096 UTF-8 bytes without controls")
    window_uuid, terminal_id, _, label = target
    # An overlay must never activate a different window or cycle a split.
    locked = os.getenv("LINUXUTILS_OVERLAY_XID")
    bridge = locked and os.getenv("LINUXUTILS_BRIDGE_PANE") == terminal_id
    if bridge:
        window_id = hex(int(locked))
    elif locked:
        window_id = hex(int(locked))
        _verify_owner(window_id, terminal_id)
        api = _api_for(terminal_id)
    else:
        window_id, api = focus_target(target)

    def check_focus():
        if bridge:
            if live_focus(locked) != terminal_id:
                raise DeliveryError("Selected split changed")
        else:
            _require_focus(api, window_uuid, window_id, terminal_id)

    if verify_agent:
        verify_agent()
    check_focus()
    try:
        transfer(int(window_id, 16), message, check_focus,
                 lambda: _run("xdotool", "key", "--clearmodifiers", "shift+Insert"))
    except (ImportError, RuntimeError, ValueError, OSError) as exc:
        raise DeliveryError(f"Paste uncertain ({exc}). Inspect the target before retrying.") from exc
    check_focus()
    if submit:
        if verify_agent:
            verify_agent()
        check_focus()
        _run("xdotool", "key", "--clearmodifiers", "Return")
    return f"{label}: {'Enter sent' if submit else 'draft typed'}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List current window and shell labels")
    parser.add_argument("--window", type=int)
    parser.add_argument("--shell", type=int)
    parser.add_argument("--text")
    parser.add_argument("--submit", action="store_true", help="Press Enter after typing")
    parser.add_argument("--check", action="store_true", help="Verify exact pane focus without typing or sending")
    args = parser.parse_args()
    if args.list:
        try:
            for row in terminal_rows(discover_terminals()):
                print(f"{row[2]}, {row[3]} [{row[1]}]")
            return 0
        except (dbus.DBusException, OSError) as exc:
            print(f"Pane discovery failed: {exc}")
            return 1
    if not args.window or not args.shell or (args.text is None and not args.check):
        parser.error("--window and --shell are required; --text is required unless --check is used")
    if args.check and (args.text is not None or args.submit):
        parser.error("--check cannot be combined with --text or --submit")
    try:
        target = resolve_target(args.window, args.shell)
        if args.check:
            original = _active_window()
            try:
                focus_target(target)
                print(f"Exact pane verified: {target[2]}, {target[3]} [{target[1]}]. No text sent.")
            finally:
                if _active_window() != original:
                    try:
                        _focus_window(hex(original))
                    except (DeliveryError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                        print("Warning: original window focus could not be restored")
            return 0
        print(f"Target: {target[2]}, {target[3]} [{target[1]}]")
        print(f"Message: {args.text}")
        action = "type and press Enter" if args.submit else "type a draft without Enter"
        if input(f"Type SEND to {action}: ").strip() != "SEND":
            print("Not sent")
            return 1
        print(send_to_pane(target, args.text, submit=args.submit))
        return 0
    except (DeliveryError, dbus.DBusException, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        print(f"Pane delivery failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
