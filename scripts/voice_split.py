#!/usr/bin/env python3
"""Open a horizontal voice pane, keeping the originating agent's UUID."""
import argparse
import fcntl
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys

import dbus

from agent_reply_ledger import state_root
from voice_note import discard_queued_keys, send_to_shell
from voice_send_pane import DeliveryError, _api_for, resolve_pane_id
from voice_terminator_targets import discover_terminals, focused_window_rows, foreground_ssh_panes, local_agent_panes, local_agent_workspace

HERE = Path(__file__).resolve()


def overlay_socket():
    from gi.repository import GLib
    return str(Path(GLib.get_user_runtime_dir()) / "cke-voice-restore.sock")


def restore_overlay():
    """A running take owns Start+V even if a notes window now has focus."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.setblocking(False)
        try:
            client.sendto(b"restore", overlay_socket())
        except (FileNotFoundError, ConnectionRefusedError):
            return False
        except BlockingIOError:
            pass  # A restore is already queued.
    return True


class OtherApplication(DeliveryError):
    """Focused client does not belong to a Terminator D-Bus service."""


def notes_action(xid, summary):
    """Route app shortcuts by window role. Each app checks its focused XID again."""
    try:
        role = subprocess.check_output(["xprop", "-id", str(xid), "WM_WINDOW_ROLE"],
                                       text=True, timeout=1, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    role = role.strip().partition(" = ")[2]
    if role == '"linuxutilities-workspace-center"' and not summary:
        name = "org.linuxutilities.WorkspaceCenter"
    elif role == '"linuxutilities-notes"':
        name = "com.antshiv.LinuxUtilities.DayNotes"
    else:
        return False
    app = dbus.SessionBus().get_object(name, "/" + name.replace(".", "/"))
    actions = dbus.Interface(app, "org.gtk.Actions")
    actions.Activate("read" if summary else "talk", dbus.Array([dbus.UInt32(xid)], signature="v"),
                     dbus.Dictionary({}, signature="sv"))
    return True


def active_origin(xid):
    """Match the active X11 client to its own Terminator D-Bus process."""
    def active():
        return int(subprocess.check_output(["xdotool", "getactivewindow"], text=True))

    if active() != xid:
        raise DeliveryError("Focus changed. Press the shortcut again in your target pane.")
    pid = int(subprocess.check_output(["xdotool", "getwindowpid", str(xid)], text=True))
    bus = dbus.SessionBus()
    daemon = dbus.Interface(bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus"), "org.freedesktop.DBus")
    names = [name for name in bus.list_names() if name.startswith("net.tenshu.Terminator")
             and int(daemon.GetConnectionUnixProcessID(name)) == pid]
    if not names:
        raise OtherApplication("Focus a Terminator pane first.")
    if len(names) != 1:
        raise DeliveryError("Ambiguous Terminator services")
    api = dbus.Interface(bus.get_object(names[0], "/net/tenshu/Terminator2"), names[0])
    origin = str(api.get_focused_terminal() or "")
    if origin not in api.get_terminals() or active() != xid:
        raise DeliveryError("The focused Terminator pane is unavailable.")
    return origin


def request_summary(target):
    pane = target[1]
    if pane in foreground_ssh_panes():
        raise DeliveryError("Spoken summary playback currently reads local agent files. Use Talk to ask the remote agent for a written update.")
    workspace = local_agent_workspace(pane, foreground=True)
    if workspace is None:
        raise DeliveryError("Focus a local Codex, Qwen, or Copilot prompt to request a summary.")

    def check_agent():
        if local_agent_workspace(pane, foreground=True) != workspace:
            raise DeliveryError("The agent in this pane changed during the summary request.")

    prompt = ("Give me a short spoken status update on this conversation. "
              "Say what you worked on most recently, what is verified, and what needs my attention.")
    directory = state_root() / pane.removeprefix("urn:uuid:")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (directory / ".request.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("A spoken summary is already in progress for this pane.")
            return 0
        print("TTS  ·  Requesting a fresh agent summary. No microphone needed.", flush=True)
        send_to_shell(prompt, None, None, False, pane_id=pane, read_reply=True,
                      review=lambda *_: True, verify_agent=check_agent, keep_latest=True)
    return 0


def voice_turn(origin, summary=False, server=None, port=8110, server_model=None, tts_port=8111):
    rows = focused_window_rows(discover_terminals(), origin)
    agents = local_agent_panes()
    ssh = foreground_ssh_panes()
    agents.update(dict.fromkeys(ssh, "SSH"))
    target = next(row for row in rows if row[1] == origin)
    if origin not in agents:
        choices = [row for row in rows if row[1] in agents]
        if not choices:
            print("Focus a local agent or an interactive SSH pane and press the shortcut again.")
            return 1
        print("Choose a destination in the originating window:")
        for i, row in enumerate(choices, 1):
            print(f"  {i}. {row[2]}, {row[3]} [{agents[row[1]]}]")
        choice = input("Agent number (Enter cancels): ").strip()
        if not choice:
            return 0
        if choice not in {str(i) for i in range(1, len(choices) + 1)}:
            print("Unknown choice.")
            return 1
        target = choices[int(choice) - 1]
    if summary:
        return request_summary(target)
    print(f"Voice to {target[2]}, {target[3]} [{agents[target[1]]}]", flush=True)
    mode = ["--ssh-session", ssh[target[1]]] if target[1] in ssh else ["--ask-tts"]
    if server or server_model:
        return subprocess.call([sys.executable, str(HERE.parent.parent/"voice"), "connect",
                                *([server] if server else []), "--tts-port", str(tts_port),
                                "--port", str(port), "--pane-id", target[1],
                                *(["--model", server_model] if server_model else []),
                                *(mode if target[1] in ssh else [])])
    kit = Path(os.environ.get("VOICE_HOME", Path.home()/".local/share/linuxutilities/voice")).expanduser()
    if (kit/"ready").is_file() and not any(os.environ.get(k) for k in ("LINUXUTILS_CKE_ROOT", "LINUXUTILS_WHISPER_RUN_DIR")):
        mode.extend(["--cke", str(kit/"cke"), "--run-dir", str(kit/"run")])
    return subprocess.call([sys.executable, str(HERE.with_name("voice_note.py")),
                            "--pane-id", target[1], "--allow-default-mic", *mode])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--note", action="store_true")
    parser.add_argument("--server-model")
    parser.add_argument("--tts-port", type=int, default=8111)
    parser.add_argument("--server", help="CKE SSH destination")
    parser.add_argument("--port", type=int, default=8110)
    parser.add_argument("--classic", action="store_true", help="Open the original model picker in Terminator")
    parser.add_argument("--origin-xid", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--summary", action="store_true", help="Ask the selected agent for a fresh spoken status update")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--active-window", type=int, help="AwesomeWM invoking X11 window ID")
    mode.add_argument("--record-for", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if (args.active_window and not any((args.note, args.summary, args.server,
                                           args.server_model, args.classic))
                and restore_overlay()):
            return 0
        if args.active_window and not args.note and not args.server_model and not args.classic and not args.server and notes_action(args.active_window, args.summary):
            return 0
        # Opt in without changing the installed AwesomeWM key map. Leave the
        # summary, remote mode and explicit split-pane commands untouched.
        flag = Path(os.getenv("XDG_CONFIG_HOME", Path.home()/".config"))/"linuxutilities/voice-overlay"
        if args.active_window and not args.note and not args.server_model and not args.summary and not args.server and not args.classic and flag.is_file():
            os.execv(sys.executable, [sys.executable, str(HERE.with_name("voice_overlay.py")),
                                     "overlay", "--active-window", str(args.active_window)])
        if args.record_for:
            if args.origin_xid:
                os.environ["LINUXUTILS_VOICE_XID"] = str(args.origin_xid)
            if args.note:
                print("\033[1;36mCKE VOICE   /   LOCAL NOTE\033[0m", flush=True)
                status = subprocess.call([sys.executable, str(HERE.with_name("voice_note.py")),
                                        "--live", "--allow-default-mic", "--copy-note",
                                        "--server-port", str(args.port), "--server-model", args.server_model or "whisper"])
                if status and sys.stdin.isatty():
                    input("Check your microphone in Pavucontrol. Press Enter to close. ")
                return status
            return voice_turn(args.record_for, args.summary, args.server, args.port, args.server_model, args.tts_port)
        origin = active_origin(args.active_window) if args.active_window else os.environ.get("TERMINATOR_UUID")
        if not origin:
            raise DeliveryError("Run from a Terminator shell, or press Super+V in Terminator.")
        resolve_pane_id(origin)
        api = _api_for(origin)
        command = [sys.executable, str(HERE), "--record-for", origin]
        if args.server:
            command.extend(["--server", args.server])
        if args.server or args.server_model:
            command.extend(["--port", str(args.port), "--tts-port", str(args.tts_port)])
        if args.server_model:
            command.extend(["--server-model", args.server_model])
        if args.active_window:
            command.extend(["--origin-xid", str(args.active_window)])
        if args.note:
            command.append("--note")
        if args.summary:
            command.append("--summary")
        title = "Voice note" if args.note else ("Agent summary" if args.summary else "Voice to agent")
        child = str(api.hsplit(origin, {"execute": shlex.join(command), "title": title}))
        if not child.startswith("urn:uuid:"):
            raise DeliveryError(child)
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, dbus.DBusException) as exc:
        print(f"Voice pane: {exc}", file=sys.stderr)
        if args.active_window:
            subprocess.run(["notify-send", "Voice to agent", str(exc)], check=False)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 0
    finally:
        if args.record_for and sys.stdin.isatty() and not args.note:
            try:
                discard_queued_keys()
                input("Press Enter to close the voice pane. ")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
