#!/usr/bin/env python3
"""List visible Terminator shell labels without sending input to any shell."""

import argparse
import os
from pathlib import Path
import re
import subprocess


def workday_label(pane):
    from uuid import UUID
    folder = Path(os.getenv("XDG_RUNTIME_DIR", Path.home() / ".cache")) / "linuxutilities/workday"
    try:
        return clean_title((folder / str(UUID(str(pane)))).read_text())
    except (ValueError, OSError, UnicodeError):
        return ""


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
            title = workday_label(terminal_id) or clean_title(tab_title or window_title)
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
            try:
                window_id = str(api.get_window(terminal_id))
            except dbus.DBusException as exc:
                # Detached GTK splits can remain in Terminator's pane list.
                # Offer only panes for which Terminator can identify a window.
                if exc.get_dbus_name() == "org.freedesktop.DBus.Python.AttributeError":
                    continue
                raise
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


def agent_kind(command, process_name):
    """Identify known local agent CLIs, never using a window title as evidence."""
    if process_name in {"codex", "codex-linux-x64"}:
        return "Codex"
    if process_name in {"qwen", "qwen-code"}:
        return "Qwen"
    if process_name != "node":
        return None
    program = command[1] if len(command) > 1 else ""
    if program.endswith("/codex") or "/@openai/codex/" in program:
        return "Codex"
    if "/qwen-code/" in program or program.endswith("/qwen"):
        return "Qwen"
    return None


def process_agent_kind(entry, name):
    if name in {"MainThread", "copilot"}:
        # Native Copilot may rename its main thread. An updated executable
        # can still be running under the kernel's " (deleted)" suffix.
        executable = os.readlink(entry / "exe").removesuffix(" (deleted)")
        if Path(executable).name == "copilot":
            return "Copilot"
        return None
    command = (entry / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
    return agent_kind(command, name)


def local_agent_panes(proc_root=Path("/proc")):
    """Associate a shell's Terminator UUID with agents on that same local TTY."""
    panes = {}
    agents = {}
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text(encoding="utf-8").strip()
            if name not in {"bash", "zsh", "fish", "codex", "codex-linux-x64",
                            "qwen", "qwen-code", "node", "copilot", "MainThread"}:
                continue
            tty = os.readlink(entry / "fd/0")
            if not tty.startswith("/dev/pts/"):
                continue
            if name in {"bash", "zsh", "fish"}:
                environment = (entry / "environ").read_bytes().split(b"\0")
                for item in environment:
                    if item.startswith(b"TERMINATOR_UUID=urn:uuid:"):
                        panes[item.split(b"=", 1)[1].decode("ascii")] = tty
                        break
            else:
                kind = process_agent_kind(entry, name)
                if kind:
                    agents.setdefault(tty, set()).add(kind)
        except (OSError, UnicodeError):
            continue
    return {pane: ", ".join(sorted(agents[tty])) for pane, tty in panes.items()
            if tty in agents}


def foreground_ssh_panes(proc_root=Path("/proc")):
    """Map a pane UUID to the identity of its interactive foreground SSH client."""
    sessions = {}
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() != "ssh":
                continue
            tty = os.readlink(entry / "fd/0")
            if not tty.startswith("/dev/pts/"):
                continue
            # stat fields 5, 8 and 22 are pgrp, foreground pgrp and start time.
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            if fields[2] != fields[5] or int(fields[5]) <= 0:
                continue
            for item in (entry / "environ").read_bytes().split(b"\0"):
                if item.startswith(b"TERMINATOR_UUID=urn:uuid:"):
                    pane = item.split(b"=", 1)[1].decode("ascii")
                    sessions.setdefault(pane, []).append(f"{entry.name}:{fields[19]}")
                    break
        except (OSError, ValueError, IndexError):
            continue
    return {pane: ids[0] for pane, ids in sessions.items() if len(ids) == 1}


def local_agent_workspace(pane_id, proc_root=Path("/proc"), *, foreground=False, identity=False):
    """Return one verified local agent's working directory for an exact pane."""
    tty = None
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text(encoding="utf-8").strip() not in {"bash", "zsh", "fish"}:
                continue
            if f"TERMINATOR_UUID={pane_id}".encode() in (entry / "environ").read_bytes().split(b"\0"):
                tty = os.readlink(entry / "fd/0")
                break
        except (OSError, UnicodeError):
            continue
    if not tty or not tty.startswith("/dev/pts/"):
        return None
    workspaces = set()
    members = set()
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if os.readlink(entry / "fd/0") != tty:
                continue
            name = (entry / "comm").read_text(encoding="utf-8").strip()
            kind = process_agent_kind(entry, name)
            if kind:
                if foreground or identity:
                    # /proc/PID/stat fields 5 and 8 are process group and foreground TTY group.
                    fields = (entry / "stat").read_text().rsplit(")", 1)[-1].split()
                    if len(fields) < 6 or fields[2] != fields[5] or fields[5] == "-1":
                        continue
                workspace = Path(os.readlink(entry / "cwd")).resolve()
                if identity:
                    # Codex's node launcher and native child are one foreground job.
                    # Bind the entire set so replacing either process invalidates delivery.
                    if len(fields) < 20:
                        return None
                    workspaces.add((workspace, tty, fields[2], kind))
                    members.add((entry.name, fields[19]))
                else:
                    workspaces.add(workspace)
        except (OSError, UnicodeError):
            continue
    if len(workspaces) != 1:
        return None
    result = next(iter(workspaces))
    return (*result, frozenset(members)) if identity else result


def foreground_prompt(pane_id, proc_root=Path("/proc")):
    """Only allow paste without submit in a stable foreground shell or SSH client."""
    matches = []
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text().strip()
            if name not in {"bash", "zsh", "fish", "ssh"}:
                continue
            if f"TERMINATOR_UUID={pane_id}".encode() not in (entry/"environ").read_bytes().split(b"\0"):
                continue
            fields = (entry/"stat").read_text().rsplit(")", 1)[1].split()
            tty = os.readlink(entry/"fd/0")
            if (tty.startswith("/dev/pts/") and len(fields) >= 20
                    and entry.name == fields[2] == fields[5]):
                matches.append((name, entry.name, fields[19], tty))
        except (OSError, UnicodeError, IndexError):
            continue
    return matches[0] if len(matches) == 1 else None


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
        terminals = discover_terminals()
        if not any(terminal[1] == focused for terminal in terminals):
            continue
        return terminals, focused
    raise RuntimeError("No focused Terminator pane found")


def focused_window_rows(terminals, focused):
    rows = terminal_rows(terminals)
    matching = [row for row in rows if row[1] == focused]
    if len(matching) != 1:
        raise RuntimeError("Invoking Terminator pane is no longer available")
    window_id = matching[0][0]
    return [row for row in rows if row[0] == window_id]


def focused_window_title(terminals, focused):
    for _, terminal_id, window_title, _ in terminals:
        if terminal_id == focused:
            return clean_title(window_title)
    raise RuntimeError("Invoking Terminator pane is no longer available")


def existing_pane_titles(rows, focused):
    from terminator_pane_titles import scan_pane_titles
    from voice_send_pane import _api_for

    return scan_pane_titles(_api_for(focused), rows[0][0],
                            [row[1] for row in rows], focused)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speak", action="store_true", help="Read the discovered labels aloud")
    parser.add_argument("--tsv", action="store_true", help="Machine-readable window, terminal, group and label")
    parser.add_argument("--focused-window", action="store_true", help="List only the focused Terminator window")
    parser.add_argument("--scan-titles", action="store_true",
                        help="Read pane headers via accessibility; briefly cycles this window and restores focus")
    parser.add_argument("--agents-only", action="store_true",
                        help="List panes with a verified local Codex, Qwen, or Copilot process on their TTY")
    args = parser.parse_args()
    if args.scan_titles and not args.focused_window:
        parser.error("--scan-titles requires --focused-window")
    try:
        if args.focused_window:
            terminals, focused = focused_window_terminals()
            rows = focused_window_rows(terminals, focused)
            window_title = focused_window_title(terminals, focused)
        else:
            focused = None
            rows = terminal_rows(discover_terminals())
            window_title = None
    except Exception as exc:
        print(f"Terminator discovery unavailable: {type(exc).__name__}")
        return 1
    if not rows:
        print("No Terminator shells found.")
        return 0
    scanned_titles = {}
    if args.scan_titles:
        try:
            scanned_titles = existing_pane_titles(rows, focused)
        except Exception as exc:
            print(f"Pane title scan unavailable: {exc}")
            return 1
    if args.agents_only:
        agents = local_agent_panes()
        rows = [row for row in rows if row[1] in agents]
        if not rows:
            print("No local Codex, Qwen, or Copilot agent panes found; remote agents are not inferred from titles.")
            return 0
    labels = []
    agents = local_agent_panes() if args.focused_window or args.agents_only else {}
    for row in rows:
        label = row[3]
        if args.focused_window:
            shell_number, title = label.split(": ", 1)
            current = " (current)" if row[1] == focused else ""
            label = f"{shell_number}{current}: {scanned_titles.get(row[1]) or title}"
        rendered = f"{row[2]}, {label[0].lower()}{label[1:]}"
        if args.focused_window:
            rendered += f" [agent: {agents.get(row[1], 'not verified locally')}]"
        elif args.agents_only:
            rendered += f" [agent: {agents[row[1]]}; pane: {row[1]}]"
        labels.append(rendered)
    if args.tsv:
        print("\n".join("\t".join((*row, "1" if row[1] == focused else "0")) for row in rows))
    else:
        if window_title and not scanned_titles:
            print(f"{rows[0][2]}; current title: {window_title}")
        print("\n".join(labels))
        if args.focused_window and not args.scan_titles:
            print("Use --scan-titles to read existing pane headers; it briefly cycles panes and restores focus.")
    if args.speak:
        spoken = ([f"{rows[0][2]} current title: {window_title}"] if window_title else []) + labels[:30]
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
