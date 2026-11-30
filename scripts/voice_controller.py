#!/usr/bin/env python3
"""Browse local agent panes by ear, dictate a turn, and hear the reply."""
import argparse
from pathlib import Path
import select
import subprocess
import tempfile
import time

import dbus

from voice_agent import (DEFAULT_CKE, DEFAULT_MODEL, DEFAULT_RUN_DIR, JS_EVENT, VoiceError,
                         gamepad_button_event, record_audio, transcribe)
from voice_note import send_to_shell
from voice_send_pane import DeliveryError
from voice_terminator_targets import discover_terminals, foreground_ssh_panes, local_agent_panes, local_agent_workspace, terminal_rows


from controller_cue import navigation_cue, say, start_cue_preparation


def press(device, allowed=None, timeout=None):
    # A fresh descriptor drops presses made during the spoken prompt or last turn.
    # Linux reports held buttons on open as initialization events; ignore them.
    deadline = None if timeout is None else time.monotonic() + timeout
    with device.open("rb", buffering=0) as pad:
        while True:
            remaining = None if deadline is None else max(0, deadline - time.monotonic())
            if not select.select([pad], [], [], remaining)[0]:
                return None
            raw = pad.read(JS_EVENT.size)
            if not raw:
                raise VoiceError("Controller disconnected.")
            event = gamepad_button_event(raw)
            if event and event[1] == 1 and (allowed is None or event[0] in allowed):
                return event[0]


def controls(device, actions=("next agent", "talk", "cancel or exit")):
    buttons = []
    for action in actions:
        while True:
            say(f"Press the button you want to use for {action}.")
            button = press(device)
            if button not in buttons:
                buttons.append(button)
                break
            say("That button is already in use. Choose another.")
    return buttons


def destinations():
    agents = local_agent_panes()
    agents.update(dict.fromkeys(foreground_ssh_panes(), "SSH"))
    return [(row, agents[row[1]]) for row in terminal_rows(discover_terminals()) if row[1] in agents]


def label(row):
    shell = row[3].split(":", 1)[0]
    return f"{row[2]}, {shell}"


def review_turn(device, talk, cancel, row, transcript):
    say(f"You said: {transcript}. Destination: {label(row)}. Press talk to send or cancel to discard.")
    if press(device, {talk, cancel}, timeout=60) == talk:
        print("Sending.", flush=True)
        return True
    say("Discarded.")
    return None


def session(device):
    start_cue_preparation()
    next_button, talk, cancel = controls(device)
    selected = None
    say("Use next to browse agents across windows. Talk starts and stops recording. Cancel exits the menu.")
    while True:
        choices = destinations()
        ids = [row[1] for row, _ in choices]
        if not ids:
            say("No local agents or foreground SSH sessions found. Press next to scan again, or cancel to exit.")
            if press(device, {next_button, cancel}) == cancel:
                return
            continue
        selected = selected if selected in ids else ids[0]
        row, agent = choices[ids.index(selected)]
        with navigation_cue(f"{label(row)}. {agent}."):
            action = press(device, {next_button, talk, cancel})
        if action == cancel:
            return
        if action == next_button:
            selected = ids[(ids.index(selected) + 1) % len(ids)]
            continue
        dictate(device, talk, cancel, row)


def dictate(device, talk, cancel, row):
    selected = row[1]
    ssh = foreground_ssh_panes().get(selected)
    workspace = None if ssh else local_agent_workspace(selected, foreground=True)
    if not ssh and workspace is None:
        say("This pane has no foreground agent. Choose another pane.")
        return

    def verify_agent():
        if local_agent_workspace(selected, foreground=True) != workspace:
            raise DeliveryError("The selected pane changed. Check the destination before sending.")

    with tempfile.TemporaryDirectory(prefix="voice-controller-") as directory:
        wav = Path(directory) / "request.wav"
        say("Speak after this prompt. Press talk again to stop.")
        with device.open("rb", buffering=0) as pad:
            record_audio(wav, None, gamepad_fd=pad.fileno(), ptt_button=talk, gamepad_toggle=True)
        print("Transcribing.", flush=True)
        words = transcribe(wav, Path(directory) / "transcript.json", DEFAULT_CKE, DEFAULT_MODEL,
                           DEFAULT_RUN_DIR)
    def review(target, transcript):
        if ssh:
            say("SSH destination. Talk submits to the current remote prompt with Enter.")
        return review_turn(device, talk, cancel, target, transcript)
    send_to_shell(words, None, None, False, pane_id=selected, read_reply=not ssh, review=review,
                  verify_agent=None if ssh else verify_agent, ssh_session=ssh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", type=Path, default=Path("/dev/input/js0"))
    args = parser.parse_args()
    try:
        session(args.device)
    except KeyboardInterrupt:
        return 130
    except (OSError, VoiceError, DeliveryError, ValueError, dbus.DBusException, subprocess.SubprocessError) as exc:
        notice = f"Voice controller stopped. {exc}"
        print(notice, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
