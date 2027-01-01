"""Desktop-specific launch conventions. Keep all child arguments separate."""

import os
import shutil
from pathlib import Path

TERMINALS = {
    "xdg-terminal-exec": [],
    "gnome-terminal": ["--wait", "--"],
    "konsole": ["--separate", "-e"],
    "xfce4-terminal": ["--disable-server", "--execute"],
    "mate-terminal": ["--disable-factory", "-x"],
    "kgx": ["--"],
    "ptyxis": [
        "--",
    ],
    "terminator": ["-u", "-x"],
    "x-terminal-emulator": ["-e"],
    "kitty": ["--"],
    "alacritty": ["-e"],
    "foot": ["--"],
    "xterm": ["-e"],
}


def desktop():
    return (
        os.environ.get("XDG_CURRENT_DESKTOP")
        or os.environ.get("DESKTOP_SESSION")
        or "Linux"
    )


def terminal_command(argv):
    preferred = os.environ.get("TERMINAL", "")
    if not preferred and os.getenv("LINUXUTILITIES_PORTABLE") != "1":
        preferred = "terminator"
    for program in dict.fromkeys([preferred, *TERMINALS]):
        if program and shutil.which(program):
            return [program, *TERMINALS.get(Path(program).name, ["-e"]), *argv]
    raise FileNotFoundError(
        "Install a terminal emulator or set TERMINAL to its executable."
    )


def keyboard_command():
    for name in desktop().lower().split(":"):
        for session, command in (
            ("cinnamon", ["cinnamon-settings", "keyboard"]),
            ("gnome", ["gnome-control-center", "keyboard"]),
            ("kde", ["systemsettings", "kcm_keys"]),
            ("plasma", ["systemsettings", "kcm_keys"]),
            ("xfce", ["xfce4-keyboard-settings"]),
            ("mate", ["mate-keybinding-properties"]),
        ):
            if session in name and shutil.which(command[0]):
                return command
    return None
