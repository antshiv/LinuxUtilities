"""Independent adapters for Input Remapper 2 presets, Solaar and ratbagctl."""

import json
import os
import re
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

BUTTONS = {275: "Side", 276: "Extra", 277: "Forward", 278: "Back", 279: "Task"}
ACTIONS = {
    "Copy": "modify(KEY_LEFTCTRL,key(KEY_C))",
    "Paste": "modify(KEY_LEFTCTRL,key(KEY_V))",
    "Undo": "modify(KEY_LEFTCTRL,key(KEY_Z))",
    "Redo": "modify(KEY_LEFTCTRL,key(KEY_Y))",
    "Save": "modify(KEY_LEFTCTRL,key(KEY_S))",
    "Find": "modify(KEY_LEFTCTRL,key(KEY_F))",
    "New tab": "modify(KEY_LEFTCTRL,key(KEY_T))",
    "Next tab": "modify(KEY_LEFTCTRL,key(KEY_TAB))",
    "Previous tab": "modify(KEY_LEFTCTRL,modify(KEY_LEFTSHIFT,key(KEY_TAB)))",
    "Go back": "modify(KEY_LEFTALT,key(KEY_LEFT))",
    "Go forward": "modify(KEY_LEFTALT,key(KEY_RIGHT))",
    "Play / pause": "KEY_PLAYPAUSE",
    "Volume up": "KEY_VOLUMEUP",
    "Volume down": "KEY_VOLUMEDOWN",
    "Mute": "KEY_MUTE",
    "Dictation (Super+V)": "modify(KEY_LEFTMETA,key(KEY_V))",
    "Escape": "KEY_ESC",
}
PRESET = "LinuxUtilities"
PRESETS = Path.home() / ".config/input-remapper-2/presets"


def supported_buttons(mouse):
    # Kernel sysfs bitmaps print the most significant machine word first.
    try:
        words = (mouse.source / "capabilities/key").read_text().split()
        mask = 0
        for word in words:
            mask = (mask << (8 * struct.calcsize("L"))) | int(word, 16)
    except (OSError, ValueError):
        return {}
    return {code: name for code, name in BUTTONS.items() if mask & (1 << code)}


def preset_path(mouse):
    name = mouse.name
    if not name or name in (".", "..") or re.search(r'[/\\?%*:|"<>\x00-\x1f]', name):
        raise ValueError("Use Input Remapper directly for this device name.")
    path = PRESETS / name / (PRESET + ".json")
    if any(p.is_symlink() for p in (path, path.parent, PRESETS, PRESETS.parent)):
        raise ValueError("Linked preset folders require manual setup.")
    return path


def preset_data(mouse, choices):
    available = supported_buttons(mouse)
    if not choices or any(
        code not in available or action not in ACTIONS
        for code, action in choices.items()
    ):
        raise ValueError("Choose an action for a supported extra button.")
    return [
        {
            "input_combination": [{"type": 1, "code": code}],
            "target_uinput": "keyboard",
            "output_symbol": ACTIONS[action],
        }
        for code, action in sorted(choices.items())
    ]


def read_preset(mouse):
    path = preset_path(mouse)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
        names = {v: k for k, v in ACTIONS.items()}
        choices = {
            row["input_combination"][0]["code"]: names[row["output_symbol"]]
            for row in data
        }
        if data == preset_data(mouse, choices):
            return choices
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    raise ValueError(
        "An edited LinuxUtilities preset already exists. Manage it in Input Remapper."
    )


def save_preset(mouse, previous, choices):
    data = preset_data(mouse, choices)
    path = preset_path(mouse)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
            if previous != read_preset(mouse):
                raise ValueError("Preset changed elsewhere. Refresh before saving.")
            if previous:
                tmp.replace(path)
            else:
                os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def run(*args):
    try:
        proc = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=dict(os.environ, LC_ALL="C"),
            check=False,
            timeout=12,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{args[0]} timed out. Check the device and refresh.") from exc
    if proc.returncode:
        raise ValueError(
            f"{args[0]} failed. Check permissions, device support and service status in Apps & macros."
        )
    return proc.stdout.strip()


def remap(mouse, start):
    if start and not read_preset(mouse):
        raise ValueError("Save a preset before starting.")
    args = [
        "input-remapper-control",
        "--command",
        "start" if start else "stop",
        "--device",
        mouse.node,
    ]
    if start:
        args.extend(["--preset", PRESET])
    run(*args)


@dataclass(frozen=True)
class Setting:
    app: str
    target: str
    name: str
    key: str
    current: str
    options: tuple
    profile: str = ""


def solaar_settings():
    # Solaar accepts substring selectors. Only target a unique mouse serial.
    output = run("solaar", "show")
    devices = []
    for block in re.split(r"(?m)^\s*Device path\s*:", output)[1:]:
        if not re.search(r"(?im)^\s*Kind\s*:\s*mouse\s*$", block):
            continue
        serial = re.search(r"(?im)^\s*Serial number:\s*([0-9a-f]{8})\s*$", block)
        if serial and serial[1].upper() not in ("00000000", "FFFFFFFF"):
            devices.append(serial[1])
    result = []
    for target in devices:
        if devices.count(target) != 1:
            continue
        text = run("solaar", "config", target)
        name = text.splitlines()[0].split(" (")[0] if text else ""
        if not name or f":{target}]" not in text.splitlines()[0]:
            continue
        for part in re.split(r"\n\s*\n", text):
            value = re.search(
                r"(?m)^(dpi|hires-smooth-invert|thumb-scroll-invert|hires-smooth-resolution) = ([^\n]+)$",
                part,
            )
            if not value:
                continue
            key, current = value[1], value[2].strip().lower()
            if key == "dpi":
                match = re.search(r"possible values: one of \[([0-9, ]+)\]", part)
                if not match:
                    continue
                options = tuple(
                    s.strip() for s in match[1].split(",") if s.strip().isdigit()
                )
            else:
                options = ("on", "off")
                current = {"true": "on", "false": "off"}.get(current, current)
            if current in options and len(options) > 1:
                result.append(Setting("solaar", target, name, key, current, options))
    return result


def ratbag_settings():
    result = []
    for line in run("ratbagctl", "list").splitlines():
        match = re.fullmatch(r"([a-zA-Z0-9][\w-]*):\s+(.+)", line.strip())
        if not match:
            continue
        target, name = match.groups()
        info = run("ratbagctl", target, "info")
        if not re.search(r"(?im)^\s*Device Type:\s*mouse\s*$", info):
            continue
        profiles = re.findall(r"(?m)^Profile (\d+):(.*)$", info)
        active = [n for n, flags in profiles if "(active)" in flags]
        enabled = tuple(n for n, flags in profiles if "(disabled)" not in flags)
        if len(active) != 1 or active[0] not in enabled:
            continue
        current = active[0]
        if len(enabled) > 1:
            result.append(
                Setting("ratbagctl", target, name, "profile", current, enabled)
            )
        details = info.split(f"Profile {current}:", 1)[1].split("\nProfile ", 1)[0]
        if "Resolutions:" in details:
            raw = run("ratbagctl", target, "dpi", "get")
            value = re.fullmatch(r"(\d+)(?:x\1)?dpi", raw)
            if value:
                options = tuple(
                    v
                    for v in run("ratbagctl", target, "dpi", "get-all").split()
                    if v.isdigit()
                )
                if value[1] in options and len(options) > 1:
                    result.append(
                        Setting(
                            "ratbagctl", target, name, "dpi", value[1], options, current
                        )
                    )
        for index, mode in re.findall(r"LED: (\d+), depth: \w+, mode: (\w+)", details):
            caps = run("ratbagctl", target, "led", index, "capabilities")
            modes = tuple(
                m
                for m in caps.removeprefix("Modes: ").split(", ")
                if m in ("on", "off", "cycle", "breathing")
            )
            if mode in modes and len(modes) > 1:
                result.append(
                    Setting(
                        "ratbagctl", target, name, "LED " + index, mode, modes, current
                    )
                )
    return result


def change(setting, choice):
    if choice not in setting.options or choice == setting.current:
        raise ValueError("Choose a different supported value.")
    scan = {"solaar": solaar_settings, "ratbagctl": ratbag_settings}[setting.app]
    if setting not in scan():
        raise ValueError("Device or setting changed. Scan again.")
    if setting.app == "solaar":
        run("solaar", "config", setting.target, setting.key, choice)
    elif setting.key == "profile":
        run("ratbagctl", setting.target, "profile", "active", "set", choice)
    elif setting.key.startswith("LED "):
        run(
            "ratbagctl",
            setting.target,
            "profile",
            setting.profile,
            "led",
            setting.key.split()[1],
            "set",
            "mode",
            choice,
        )
    else:
        run(
            "ratbagctl",
            setting.target,
            "profile",
            setting.profile,
            "dpi",
            "set",
            choice,
        )
    updated = scan()
    if not any(
        (s.target, s.name, s.key, s.current)
        == (setting.target, setting.name, setting.key, choice)
        for s in updated
    ):
        raise ValueError(
            "The device did not confirm the value. Scan again before changing it."
        )
    return updated
