#!/usr/bin/env python3
"""Poll request-matched agent summaries and build CKE speech readers on change."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import sys
import time

from agent_reply_ledger import completed_summary, load_ledger, publish_latest_summary, update_request
from cke_summary_reader import make_reader
from voice_send_pane import resolve_target
from terminal_speech_player import play_audio


def select_request(records, request_id=None, pane_id=None):
    matches = [row for row in records if (request_id is None or row.get("id") == request_id) and
               (pane_id is None or row.get("pane_id") == pane_id)]
    if not matches:
        raise ValueError("No matching voice request in the local ledger")
    return matches[-1]


def reader_audio(page):
    return page.with_suffix("").with_suffix(".wav")


def cached_reader(record, digest):
    name = record.get("reader_path")
    if name and record.get("reader_hash") == digest:
        page = Path(name)
        if page.is_file() and reader_audio(page).is_file():
            return page
    return None


def summary_state(record):
    try:
        completed = completed_summary(record)
    except (OSError, UnicodeError, ValueError) as exc:
        return f"invalid summary: {exc}", None
    if completed is None:
        return record.get("delivery", "pending"), None
    _, digest = completed
    if cached_reader(record, digest):
        return "reader ready, unchanged", completed
    return "new completed summary", completed


def wait_for_summary(record, seconds):
    deadline = time.monotonic() + seconds
    while True:
        status, completed = summary_state(record)
        if completed is not None:
            return completed
        if status.startswith("invalid summary"):
            raise ValueError(status)
        if time.monotonic() >= deadline:
            raise TimeoutError(f"No matching completed summary after {seconds} seconds; delivery is not proven")
        time.sleep(min(2, max(0, deadline - time.monotonic())))


def pronounce(body, path):
    if path is None:
        path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "linuxutilities/pronunciations.json"
        if not path.exists():
            return body
    terms = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(terms, dict) or any(not k.strip() or not isinstance(v, str) or not v.strip()
                                          for k, v in terms.items()):
        raise ValueError("Pronunciations must be a JSON object mapping terms to spoken text")
    if not terms:
        return body
    # Longest complete term wins. A replacement is never expanded a second time.
    choices = "|".join(re.escape(k) for k in sorted(terms, key=len, reverse=True))
    return re.sub(r"(?<!\w)(?:" + choices + r")(?!\w)", lambda match: terms[match[0]], body)


def build_or_reuse_reader(record, completed, dictionary=None, *, play=False):
    body, digest = completed
    spoken = pronounce(body, dictionary)
    speech_digest = hashlib.sha256(spoken.encode("utf-8")).hexdigest()
    reader = cached_reader(record, digest)
    if reader and record.get("speech_hash", digest) == speech_digest:
        return reader, False
    summary_path = Path(record["summary_path"])
    def check_summary():
        current = completed_summary(record)
        if current is None or current[1] != digest:
            raise ValueError("Summary changed during synthesis")

    print("Generating speech with CKE Kokoro…", flush=True)
    with tempfile.TemporaryDirectory(dir=summary_path.parent, prefix=".spoken-") as tmp:
        speech_text = Path(tmp) / "summary.txt"
        speech_text.write_text(spoken + "\n", encoding="utf-8")
        options = {"before_play": check_summary} if play else {}
        page, count = make_reader(speech_text, summary_path.parent, f"{record['target']} - agent summary", **options)
    check_summary()
    update_request(record["id"], summary_hash=digest, reader_hash=digest,
                   reader_path=str(page), speech_phrases=count, speech_hash=speech_digest)
    return page, True


def visual_player():
    if not os.getenv("DISPLAY") or os.getenv("LINUXUTILS_TERMINAL_PLAYER") == "1":
        return None
    for path in (Path.home()/".local/share/linuxutilities/reader/scripts/voice_player.py",
                 Path(__file__).with_name("voice_player.py")):
        if path.is_file():
            return path
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Show recent requests and whether a new summary exists")
    parser.add_argument("--latest", action="store_true", help="Select the most recent completed reply in the local inbox")
    parser.add_argument("--id", help="Exact request ID from voice_note.py")
    parser.add_argument("--pane-window", type=int, help="Select the latest request for a current Terminator window")
    parser.add_argument("--pane-shell", type=int, help="Shell number within --pane-window")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                        help="Poll for a matching completed summary before returning")
    parser.add_argument("--listen", action="store_true", help="Create or reuse a synchronized Kokoro reader")
    parser.add_argument("--open", action="store_true", help="Open the reader in your browser; implies --listen")
    parser.add_argument("--play", action="store_true", help="Play in this terminal with pause, seek and speed controls (q closes)")
    parser.add_argument("--buffered", action="store_true", help="Wait for the complete WAV and open the player")
    parser.add_argument("--speed", type=float, metavar="RATE", help="Initial playback rate, 0.5 to 3 (default 1)")
    parser.add_argument("--pronunciations", type=Path, metavar="JSON", help="Use this pronunciation dictionary for synthesis")
    args = parser.parse_args()
    if args.buffered and not args.play:
        parser.error("--buffered requires --play")
    if args.play and args.speed is None:
        try:
            args.speed = float(os.environ.get("LINUXUTILS_PLAYBACK_SPEED", "1"))
        except ValueError:
            parser.error("LINUXUTILS_PLAYBACK_SPEED must be a number from 0.5 to 3")
    if args.speed is not None and (not args.play or not 0.5 <= args.speed <= 3):
        parser.error("--speed requires --play and a rate from 0.5 to 3")
    if args.latest and (args.id or args.pane_window is not None or args.wait):
        parser.error("--latest selects an already completed reply; use it without --id, --pane-window or --wait")
    if (args.pane_window is None) != (args.pane_shell is None):
        parser.error("--pane-window and --pane-shell must be used together")
    if args.wait < 0 or args.wait > 3600:
        parser.error("--wait must be between 0 and 3600 seconds")
    if not args.list and not (args.latest or args.id or args.pane_window is not None):
        parser.error("Select --latest, --id or --pane-window/--pane-shell; use --list to see requests")
    try:
        records = load_ledger()["requests"]
        if args.list:
            for record in reversed(records[-30:]):
                status, _ = summary_state(record)
                print(f"{record['created_at']} | {record['id']} | {record['target']} | {status}")
            if not records:
                print("No voice requests with summary return paths yet.")
            return 0
        pane_id = None
        if args.pane_window is not None:
            pane_id = resolve_target(args.pane_window, args.pane_shell)[1]
        if args.latest:
            record = next((row for row in reversed(records) if summary_state(row)[1] is not None), None)
            if record is None:
                raise ValueError("No completed voice reply in the local inbox")
        else:
            record = select_request(records, args.id, pane_id)
        print(f"Request: {record['id']} | {record['target']}")
        print(f"Expected file: {record['summary_path']}")
        if args.wait:
            completed = wait_for_summary(record, args.wait)
        else:
            status, completed = summary_state(record)
            if completed is None:
                print(f"Status: {status}")
                return 1
        if record.get("keep_latest"):
            print(f"Latest pane summary: {publish_latest_summary(record, completed[0])}", flush=True)
        if args.listen or args.open or args.play:
            player = visual_player() if args.play else None
            started = time.time_ns()
            live = not player and args.play and not args.buffered and args.speed == 1.0
            page, built = build_or_reuse_reader(record, completed, args.pronunciations, play=live)
            print(f"Reader: {page} ({'newly synthesized' if built else 'unchanged, reused'})")
            if args.play and (not live or not built):
                wav = reader_audio(page)
                if not wav.is_file():
                    raise ValueError("The saved reader audio is missing")
                if player:
                    stop = Path(os.getenv("XDG_RUNTIME_DIR",f"/run/user/{os.getuid()}"))/"antshiv-reader-stop"
                    if not stop.exists() or stop.stat().st_mtime_ns < started:
                        subprocess.run(["/usr/bin/python3",str(player),"--summary",str(wav),"--speed",str(args.speed or 1.0)],check=True)
                else:
                    play_audio(wav, args.speed or 1.0)
            if args.open:
                subprocess.run(["xdg-open", str(page)], check=True)
        else:
            print("Status: matching completed summary is ready. Add --play to hear it.")
        return 0
    except KeyboardInterrupt:
        print("Stopped waiting or reading. The agent request is still available in the inbox.", file=sys.stderr)
        return 130
    except (OSError, UnicodeError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
        print(f"Agent summary inbox: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
