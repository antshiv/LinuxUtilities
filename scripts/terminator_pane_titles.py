"""Read Terminator's visible pane headers through accessibility, with exact pane IDs."""

import os
import re
import subprocess
import time


class PaneTitleError(RuntimeError):
    pass


def _run(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=5,
                          check=True).stdout.strip()


def _active_terminator_window():
    active = int(_run("xdotool", "getactivewindow"))
    windows = set()
    for line in _run("wmctrl", "-lx").splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 3 and "terminator" in fields[2].lower():
            windows.add(int(fields[0], 16))
    if active not in windows:
        raise PaneTitleError("Run the pane-title scan from the active Terminator window")
    return active


def _title_in_pane(terminal):
    # Terminator places its editable title in the first panel of the VTE's pane.
    pane = terminal.parent.parent
    panel = pane[0]
    def labels(node):
        if node.getRoleName() == "label" and node.name:
            yield node.name
        for child in node:
            yield from labels(child)
    return next(labels(panel), "")


def focused_pane_title():
    import pyatspi

    desktop = pyatspi.Registry.getDesktop(0)
    titles = []
    def visit(node):
        if node.getRoleName() == "terminal" and node.getState().contains(pyatspi.STATE_FOCUSED):
            title = _title_in_pane(node)
            if title:
                titles.append(re.sub(r"\s+\d+x\d+$", "", title).strip())
        for child in node:
            visit(child)
    for app in desktop:
        if (app.name or "").lower() == "terminator":
            visit(app)
    if len(titles) != 1:
        raise PaneTitleError("Could not identify one focused Terminator pane header")
    return titles[0]


def scan_pane_titles(api, window_uuid, pane_ids, invoking_pane):
    """Cycle only the invoking window and restore its original pane on exit."""
    from terminatorlib.config import Config

    if Config()["keybindings"]["cycle_next"] != "<Control>Tab":
        raise PaneTitleError("Terminator next-pane shortcut is not Ctrl+Tab")
    if os.environ.get("TERMINATOR_UUID") != invoking_pane:
        raise PaneTitleError("Run the scan inside the target Terminator shell")
    active_window = _active_terminator_window()
    expected = set(pane_ids)
    if invoking_pane not in expected or len(expected) != len(pane_ids):
        raise PaneTitleError("Pane list changed before scanning")

    def current():
        pane = str(api.get_focused_terminal() or "")
        if pane not in expected or str(api.get_window(pane)) != window_uuid:
            raise PaneTitleError("Focus left the selected Terminator window")
        if _active_terminator_window() != active_window:
            raise PaneTitleError("Active window changed during pane-title scan")
        return pane

    if current() != invoking_pane:
        raise PaneTitleError("Another pane has focus; scan from its shell instead")
    titles = {}
    try:
        for _ in pane_ids:
            pane = current()
            if pane in titles:
                raise PaneTitleError("Pane cycle repeated before all panes were read")
            titles[pane] = focused_pane_title()
            _run("xdotool", "key", "--clearmodifiers", "ctrl+Tab")
            time.sleep(0.12)
        if current() != invoking_pane or set(titles) != expected:
            raise PaneTitleError("Pane cycle did not cover the selected window exactly")
        return titles
    finally:
        # A failed scan must not leave the user in another pane. Never send
        # restoration keys if another application became active meanwhile.
        for _ in pane_ids:
            try:
                if _active_terminator_window() != active_window or current() == invoking_pane:
                    break
                _run("xdotool", "key", "--clearmodifiers", "ctrl+Tab")
                time.sleep(0.12)
            except (OSError, subprocess.SubprocessError, ValueError, PaneTitleError):
                break
