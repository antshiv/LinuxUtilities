#!/usr/bin/env python3
"""List visible Terminator shell labels without sending input to any shell."""

import argparse
import os
import re
import subprocess


def clean_title(value):
    title = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or "")).strip()
    return title[:100] or "Untitled shell"


def label_terminals(terminals):
    return [f"{group}, {label[0].lower()}{label[1:]}" for _, _, group, label in terminal_rows(terminals)]


def terminal_rows(terminals):
    windows = {}
    for terminal in terminals:
        windows.setdefault(terminal[0], []).append(terminal)
    rows = []
    for window_number, window_id in enumerate(sorted(windows), 1):
        for shell_number, (_, terminal_id, window_title, tab_title) in enumerate(sorted(windows[window_id], key=lambda item: item[1]), 1):
            title = clean_title(tab_title) if tab_title else clean_title(window_title)
            rows.append((window_id, terminal_id,
                         f"Window {window_number}", f"Shell {shell_number}: {title}"))
    return rows


def discover_terminals():
    import dbus

    bus = dbus.SessionBus()
    names = sorted(name for name in bus.list_names() if name.startswith("net.tenshu.Terminator"))
    terminals = []
    for name in names:
        proxy = bus.get_object(name, "/net/tenshu/Terminator2")
        api = dbus.Interface(proxy, name)
        for terminal_id in api.get_terminals():
            terminal_id = str(terminal_id)
            window_id = str(api.get_window(terminal_id))
            try:
                window_title = str(api.get_window_title(terminal_id) or "")
            except dbus.DBusException:
                window_title = "Title unavailable for split pane"
            try:
                tab_title = str(api.get_tab_title(terminal_id) or "")
            except dbus.DBusException:
                tab_title = ""
            terminals.append((window_id, terminal_id, window_title, tab_title))
    return terminals


def focused_window_terminals():
    import dbus

    bus = dbus.SessionBus()
    preferred = os.environ.get("TERMINATOR_UUID")
    names = sorted(name for name in bus.list_names() if name.startswith("net.tenshu.Terminator"))
    for name in names:
        api = dbus.Interface(bus.get_object(name, "/net/tenshu/Terminator2"), name)
        terminal_ids = {str(terminal_id) for terminal_id in api.get_terminals()}
        focused = preferred if preferred in terminal_ids else str(api.get_focused_terminal() or "")
        if focused not in terminal_ids:
            continue
        window_id = str(api.get_window(focused))
        terminals = [terminal for terminal in discover_terminals() if terminal[0] == window_id]
        return terminals, focused
    raise RuntimeError("No focused Terminator pane found")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speak", action="store_true", help="Read the discovered labels aloud")
    parser.add_argument("--tsv", action="store_true", help="Machine-readable window, terminal, group and label")
    parser.add_argument("--focused-window", action="store_true", help="List only the focused Terminator window")
    args = parser.parse_args()
    try:
        if args.focused_window:
            terminals, focused = focused_window_terminals()
            rows = [(window_id, terminal_id, "This Terminator window",
                     f"{'Current pane' if terminal_id == focused else 'Pane ' + terminal_id[-8:]}: {label.split(': ', 1)[1]}")
                    for window_id, terminal_id, _, label in terminal_rows(terminals)]
        else:
            focused = None
            rows = terminal_rows(discover_terminals())
    except Exception as exc:
        print(f"Terminator discovery unavailable: {type(exc).__name__}")
        return 1
    if not rows:
        print("No Terminator shells found.")
        return 0
    labels = [f"{group}, {label[0].lower()}{label[1:]}" for _, _, group, label in rows]
    if args.tsv:
        print("\n".join("\t".join((*row, "1" if row[1] == focused else "0")) for row in rows))
    else:
        print("\n".join(labels))
    if args.speak:
        spoken = labels[:30]
        if len(labels) > len(spoken):
            spoken.append(f"And {len(labels) - len(spoken)} more shells are listed on screen.")
        try:
            subprocess.run(["spd-say", "-w", ". ".join(spoken)], check=True, timeout=90)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            print("Speech output unavailable; labels remain printed.")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
