#!/usr/bin/env python3
"""Navigate Terminator with a stick, or give CKE Whisper short desktop commands."""
import argparse
import fcntl
import hashlib
import json
from collections import deque
import math
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time
import wave

import dbus

from voice_agent import DEFAULT_CKE, DEFAULT_MODEL, DEFAULT_RUN_DIR, JS_EVENT, VoiceError, log_voice_error, transcribe
from controller_cue import navigation_cue, start_cue_preparation
from voice_controller import controls, dictate, label, say
from voice_send_pane import DeliveryError, _api_for, _focus_window, _x11_windows, focus_target
from voice_split import active_origin, request_summary
from voice_terminator_targets import discover_terminals, foreground_ssh_panes, local_agent_panes, terminal_rows

NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def rows_now():
    return terminal_rows(discover_terminals())


def describe(row):
    agent = "SSH" if row[1] in foreground_ssh_panes() else local_agent_panes().get(row[1], "terminal")
    return f"{label(row)}. {agent}."


def controller_layout(device):
    # js_event numbers index the kernel's ABS axis map. Hat indices vary by pad.
    with device.open("rb", buffering=0) as pad:
        count = fcntl.ioctl(pad, 0x80016a11, bytes(1))[0]  # JSIOCGAXES
        button_count = fcntl.ioctl(pad, 0x80016a12, bytes(1))[0]  # JSIOCGBUTTONS
        codes = fcntl.ioctl(pad, 0x80406a32, bytes(64))[:count]  # JSIOCGAXMAP
    directions = {0: "shell", 1: "window", 16: "shell", 17: "window"}
    # Dual Action reports the horizontal right stick as ABS_Z; other pads use ABS_RX.
    if 3 in codes or (2 in codes and 5 in codes):
        directions[3 if 3 in codes else 2] = "workspace"
    if 4 in codes or (2 in codes and 5 in codes):
        directions[4 if 4 in codes else 5] = "tab"
    axes = {index: directions[code] for index, code in enumerate(codes) if code in directions}
    if not {"shell", "window"}.issubset(axes.values()) or button_count < 4:
        raise VoiceError("This controller needs two navigation axes and four buttons.")
    name_path = Path("/sys/class/input") / device.resolve().name / "device/name"
    name = name_path.read_text().strip()
    identity = hashlib.sha256(name.encode() + bytes([button_count]) + codes).hexdigest()[:16]
    return name, axes, button_count, identity


def button_map(device, identity, count, remap):
    directory = Path(os.environ.get("XDG_CONFIG_HOME", Path.home()/".config")) / "linuxutilities"
    path = directory / f"desktop-controller-{identity}.json"
    if path.exists() and not remap:
        saved = json.loads(path.read_text())
        if (isinstance(saved, list) and len(saved) == 4 and
            all(type(key) is int and 0 <= key < count for key in saved) and len(set(saved)) == 4):
            return saved
    saved = controls(device, ("talk", "spoken summary", "cancel or exit", "select this pane"))
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as tmp:
        tmp.write(json.dumps(saved))
    os.replace(tmp.name, path)
    return saved


def stick_event(device, buttons, axes):
    # Require a return towards centre before acting on an already held axis.
    armed = dict.fromkeys(axes, True)
    with device.open("rb", buffering=0) as pad:
        while True:
            raw = pad.read(JS_EVENT.size)
            if len(raw) != JS_EVENT.size:
                raise VoiceError("Controller disconnected.")
            _, value, kind, number = JS_EVENT.unpack(raw)
            if kind == 1 and value == 1 and number in buttons:
                return buttons[number]
            if kind & 0x7f == 2 and number in armed:
                if abs(value) < 8000:
                    armed[number] = True
                elif abs(value) > 20000:
                    if kind == 2 and armed[number]:
                        return (axes[number], 1 if value > 0 else -1)
                    armed[number] = False


def report_controller_error(action, exc):
    # Subprocess exceptions can include the whole dictated message in their argv.
    if isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        cmd = exc.cmd
        name = Path(cmd[0]).name if isinstance(cmd, (list, tuple)) and cmd else "subprocess"
        reason = f"{name} timed out" if isinstance(exc, subprocess.TimeoutExpired) else f"{name} exited with code {exc.returncode}"
    else:
        reason = str(exc)
    log_voice_error(f"desktop controller {action}", VoiceError(reason))
    message = f"{action}: {reason}"
    print(message, file=sys.stderr, flush=True)
    return message


def active_terminator():
    xid = int(subprocess.check_output(["xdotool", "getactivewindow"], text=True))
    return xid, active_origin(xid)


def navigate_visible(axis, step):
    from terminatorlib.config import Config

    xid, original = active_terminator()
    if axis == "tab":
        binding, expected, key = (("next_tab", "<Control>Page_Down", "ctrl+Page_Down") if step > 0
                                  else ("prev_tab", "<Control>Page_Up", "ctrl+Page_Up"))
    else:
        binding, expected, key = (("cycle_next", "<Control>Tab", "ctrl+Tab") if step > 0
                                  else ("cycle_prev", "<Shift><Control>Tab", "ctrl+shift+Tab"))
    if Config()["keybindings"][binding] != expected:
        raise DeliveryError(f"The configured Terminator shortcut for {binding} differs.")
    if active_origin(xid) != original:
        raise DeliveryError("Focus changed before navigation.")
    subprocess.run(["xdotool","key","--clearmodifiers",key], check=True, timeout=3)
    # Gtk handles the key before updating Terminator's last-focused pane.
    deadline = time.monotonic() + 0.45
    while True:
        focused = active_origin(xid)
        if focused != original:
            return focused
        if time.monotonic() >= deadline:
            return original
        time.sleep(0.03)


def navigate_window(step):
    windows = [int(xid, 16) for xid in _x11_windows()]
    if not windows:
        raise DeliveryError("Open a Terminator window first.")
    active = int(subprocess.check_output(["xdotool", "getactivewindow"], text=True))
    if active in windows:
        target = windows[(windows.index(active) + step) % len(windows)]
    else:
        target = windows[0 if step > 0 else -1]
    _focus_window(hex(target))
    return active_origin(target)


def focused_row():
    _, pane = active_terminator()
    for row in rows_now():
        if row[1] == pane:
            return row
    raise DeliveryError("The focused pane has closed.")


def joystick(device, remap=False):
    name, axes, count, identity = controller_layout(device)
    try:
        volume = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                                capture_output=True, text=True, check=False)
    except FileNotFoundError:
        print("Volume status unavailable. Continuing with controller navigation.", flush=True)
    else:
        if "[MUTED]" in volume.stdout:
            print("Speaker output is muted. Unmute your audio to hear navigation.", flush=True)
    print(f"{name}. Right stick: left/right workspace, up/down tab. Left stick: up/down window, left/right split.", flush=True)
    talk, summary, cancel, choose = button_map(device, identity, count, remap)
    buttons = {talk:"talk", summary:"summary", cancel:"exit", choose:"select"}
    start_cue_preparation()
    errors = (DeliveryError, VoiceError, dbus.DBusException, OSError, subprocess.SubprocessError)
    try:
        cue = describe(focused_row())
    except errors:
        cue = "Choose a terminal window."
    while True:
        with navigation_cue(cue):
            action = stick_event(device, buttons, axes)
        if action == "exit":
            return
        try:
            if isinstance(action, tuple):
                axis, step = action
                if axis == "workspace":
                    key = "Left" if step < 0 else "Right"
                    subprocess.run(["xdotool", "key", "Super_L+" + key], check=True, timeout=3)
                    cue = "Previous workspace." if step < 0 else "Next workspace."
                    continue
                original = None if axis == "window" else active_terminator()[1]
                pane = navigate_window(step) if axis == "window" else navigate_visible(axis, step)
                row = focused_row()
                if pane != row[1]:
                    raise DeliveryError("Focus moved during navigation.")
                cue = describe(row)
                if axis == "tab" and pane != original:
                    cue = ("Previous tab. " if step < 0 else "Next tab. ") + cue
            else:
                # Keyboard, mouse and workspace changes can all move focus
                # between button presses. Resolve the visible shell afresh.
                row = focused_row()
                cue = describe(row)
                if action == "summary":
                    request_summary(row)
                elif action == "talk":
                    dictate(device, talk, cancel, row)
                else:
                    cue = "Selected. " + cue
        except errors as exc:
            report_controller_error(action[0] if isinstance(action, tuple) else action, exc)
            cue = "Choose a terminal window."


def normalize(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def parse_command(text):
    words = [str(NUMBERS.index(w)) if w in NUMBERS else w for w in normalize(text).split()]
    cmd = " ".join(words)
    cmd = re.sub(r"^(?:select|go to|switch to) ", "", cmd)
    cmd = re.sub(r"\b(?:pane|panel)\b", "shell", cmd)
    if cmd in ("agent status", "read agent status", "read agents"):
        return "speak_agents", ()
    if cmd in ("my eyes are tired", "eye comfort mode"):
        return "comfort", ()
    if cmd in ("rest my eyes", "take an eye break"):
        return "eye_break", ()
    if cmd in ("open command center", "open workspace center", "return to command center"):
        return "center", ()
    match = re.fullmatch(r"workspace ([1-9])(?: window ([1-9][0-9]?))?(?: tab ([1-9][0-9]?))? shell ([1-9][0-9]?)", cmd)
    if match:
        return "visit", tuple(int(v or 1) for v in match.groups())
    if cmd in ("install on android", "install antshiv network on android"):
        return "android_qr", ()
    if cmd in ("open printers", "open printer settings"):
        return "printers", ()
    for pattern, kind in ((r"window (\d+) shell (\d+) (?:read )?summary", "target_summary"),
                          (r"window (\d+)(?: shell (\d+))?", "window"), (r"shell (\d+)", "shell"),
                          (r"open (\d+) tabs?", "tabs")):
        match = re.fullmatch(pattern, cmd)
        if match:
            args = tuple(int(v) for v in match.groups() if v is not None)
            if all(1 <= v <= (3 if kind == "tabs" else 99) for v in args):
                return kind, args
    return {"open terminator":("open", ()), "open a tab":("tabs", (1,)),
            "ssh to p3":("ssh", ()), "ssh to p 3":("ssh", ()), "s s h to p 3":("ssh", ()),
            "start codex session":("codex", ()), "start codex":("codex", ()),
            "start codex on p3":("remote_codex", ()), "start codex on p 3":("remote_codex", ()),
            "read summary":("summary", ()), "dictate":("dictate", ()), "stop listening":("stop", ())}.get(cmd)


def capture_phrase(path, limit=12):
    # Pulse's default source uses PipeWire on this desktop. Keep 250 ms of pre-roll.
    from array import array
    proc = subprocess.Popen(["parec", "--raw", "--rate=16000", "--channels=1", "--format=s16le", "--latency-msec=40"],
                            stdout=subprocess.PIPE)
    frames = bytearray()
    pre = deque(maxlen=6)
    quiet = 0
    deadline = time.monotonic() + limit
    try:
        while time.monotonic() < deadline:
            if not select.select([proc.stdout], [], [], 0.25)[0]:
                continue
            raw = os.read(proc.stdout.fileno(), 1280)
            if not raw:
                raise VoiceError("Microphone capture ended.")
            samples = array("h", raw)
            rms = math.sqrt(sum(x*x for x in samples)/max(1,len(samples)))
            if not frames and rms < 300:
                pre.append(raw)
                continue
            if not frames:
                frames.extend(b"".join(pre))
            frames.extend(raw)
            quiet = quiet + len(raw) if rms < 300 else 0
            if quiet >= 28800:
                break
        else:
            # Do not execute a phrase whose ending might have been cut off.
            return False
    finally:
        proc.terminate()
        proc.wait()
        proc.stdout.close()
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(frames)
    return True


def hear(limit=12):
    with tempfile.TemporaryDirectory(prefix="desktop-command-") as tmp:
        wav = Path(tmp)/"command.wav"
        if not capture_phrase(wav, limit):
            return ""
        return transcribe(wav, Path(tmp)/"asr.json", DEFAULT_CKE, DEFAULT_MODEL,
                          DEFAULT_RUN_DIR)


def hands_free():
    from voice_note import send_to_shell
    from voice_terminator_targets import local_agent_workspace
    pane = os.environ.get("TERMINATOR_UUID")
    say("Voice commands on. Say window two pane three, open printers, or stop listening. Pause after speaking.")
    while True:
        text = hear()
        if not text:
            continue
        intent = parse_command(text)
        if not intent:
            say("Unknown command. Try window one, shell two, open a tab, dictate, or read summary.")
            continue
        kind, args = intent
        if kind == "stop":
            say("Listening stopped.")
            return
        if kind in ("center", "visit", "speak_agents", "eye_break", "comfort"):
            say(f"{text}. Say confirm to continue.")
            if normalize(hear()) != "confirm":
                say("Cancelled.")
                continue
            script = Path(__file__).with_name("workspace_center.py")
            if not script.exists():
                say("Install the Linux Utilities desktop to open the workspace center.")
                continue
            options = ["--visit", *map(str, args)] if args else []
            if kind == "speak_agents":
                options = ["--speak"]
            elif kind == "comfort":
                options = ["--comfort"]
            elif kind == "eye_break":
                options = ["--rest"]
            # Navigation alone must never arm a different pane for dictated text.
            pane = None
            try:
                subprocess.Popen(["/usr/bin/python3", str(script), *options])
            except OSError:
                say("Cannot open the workspace center.")
            continue
        if kind == "android_qr":
            script = Path(__file__).with_name("network_install_qr.py")
            if not script.is_file():
                say("Install LinuxUtilities Desktop to show the Android download.")
                continue
            try:
                subprocess.Popen(["/usr/bin/python3", str(script)])
            except OSError:
                say("Cannot open the Android download.")
            continue
        if kind == "printers":
            say("Open printer settings. Say confirm to continue.")
            if normalize(hear()) != "confirm":
                say("Cancelled.")
                continue
            root = Path(__file__).resolve().parents[1]
            binary = root / "build/bin/linux_control_center"
            if not binary.is_file():
                binary = Path.home() / "Programs/bin/linux_control_center"
            try:
                subprocess.Popen([str(binary), str(root), "--panel", "printers"])
            except OSError:
                say("Cannot open Control Center. Check the installation.")
            continue
        rows = rows_now()
        row = next((r for r in rows if r[1] == pane), None)
        if kind in ("window", "shell", "target_summary"):
            window = f"Window {args[0]}" if kind != "shell" else (row[2] if row else None)
            index = args[-1] if kind == "shell" or len(args) == 2 else 1
            row = next((r for r in rows if r[2] == window and r[3].startswith(f"Shell {index}:")), None)
        if kind != "open" and row is None:
            say("Choose an available window and shell first.")
            continue
        if kind == "dictate":
            say("Speak your request, then pause.")
            message = hear(60)
            if not message:
                say("No complete request heard.")
                continue
            ssh = foreground_ssh_panes().get(pane)
            announcement = f"Send with Enter to the remote prompt: {message}" if ssh else f"Send {message}"
        else:
            announcement = text
        say(f"{announcement}. {describe(row) if row and kind != 'open' else ''} Say confirm to continue.")
        if normalize(hear()) != "confirm":
            say("Cancelled.")
            continue
        try:
            if kind == "open":
                subprocess.Popen(["terminator"])
            elif kind in ("window", "shell"):
                focus_target(row)
                pane = row[1]
            elif kind in ("summary", "target_summary"):
                if not any(r[1:3] == row[1:3] and r[3].split(":")[0] == row[3].split(":")[0]
                           for r in rows_now()):
                    raise DeliveryError("The selected pane changed. Choose it again.")
                request_summary(row)
            elif kind == "dictate":
                workspace = local_agent_workspace(pane, foreground=True)
                def verify():
                    if workspace is None or local_agent_workspace(pane, foreground=True) != workspace:
                        raise DeliveryError("Choose a pane with a foreground local agent.")
                if not ssh:
                    verify()
                send_to_shell(message, None, None, False, pane_id=pane, read_reply=not ssh,
                              review=lambda *_: True, verify_agent=None if ssh else verify, ssh_session=ssh)
            else:
                api = _api_for(pane)
                if kind == "tabs":
                    for _ in range(args[0]):
                        created = str(api.new_tab(pane))
                        if not created.startswith("urn:uuid:"):
                            raise DeliveryError("Tab creation failed. Check the tabs before trying again.")
                        pane = created
                else:
                    command = {"ssh":"ssh p3", "codex":"codex", "remote_codex":"ssh -t p3 codex"}[kind]
                    created = str(api.hsplit(pane, {"execute":command,"title":command}))
                    if not created.startswith("urn:uuid:"):
                        raise DeliveryError("Could not launch the requested pane.")
                    pane = created
            say("Ready for another command.")
        except (DeliveryError, VoiceError, dbus.DBusException) as exc:
            say(str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hands-free", action="store_true", help="Listen on the default microphone until stop listening")
    parser.add_argument("--device", type=Path, default=Path("/dev/input/js0"))
    parser.add_argument("--remap", action="store_true", help="Reassign the four controller buttons by ear")
    args = parser.parse_args()
    try:
        if args.hands_free:
            hands_free()
        else:
            lock_dir = Path(os.environ.get("XDG_RUNTIME_DIR", Path.home()/".cache/linuxutilities"))
            lock_dir.mkdir(parents=True, exist_ok=True)
            with (lock_dir / f"voice-desktop-{args.device.resolve().name}.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    say("The desktop controller is already running for this joystick.")
                    return 0
                joystick(args.device, args.remap)
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError, dbus.DBusException, subprocess.SubprocessError) as exc:
        # Speech itself may have failed. Always leave a terminal and file diagnostic.
        message = report_controller_error("Desktop control stopped", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
