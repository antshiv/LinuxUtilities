#!/usr/bin/env python3
"""Poll request-matched agent summaries and build CKE speech readers on change."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

from agent_reply_ledger import completed_summary, load_ledger, publish_latest_summary, update_request
from cke_summary_reader import make_reader
from voice_send_pane import resolve_target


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


def build_or_reuse_reader(record, completed, *, play=False):
    body, digest = completed
    reader = cached_reader(record, digest)
    if reader:
        return reader, False
    summary_path = Path(record["summary_path"])
    speech_text = summary_path.with_suffix(".spoken.txt")
    speech_text.write_text(body + "\n", encoding="utf-8")
    speech_text.chmod(0o600)

    def check_summary():
        current = completed_summary(record)
        if current is None or current[1] != digest:
            raise ValueError("Summary changed during synthesis")

    options = {"before_play": check_summary} if play else {}
    page, count = make_reader(speech_text, summary_path.parent,
                              f"{record['target']} - agent summary", **options)
    check_summary()
    update_request(record["id"], summary_hash=digest, reader_hash=digest,
                   reader_path=str(page), speech_phrases=count)
    return page, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Show recent requests and whether a new summary exists")
    parser.add_argument("--id", help="Exact request ID from voice_note.py")
    parser.add_argument("--pane-window", type=int, help="Select the latest request for a current Terminator window")
    parser.add_argument("--pane-shell", type=int, help="Shell number within --pane-window")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                        help="Poll for a matching completed summary before returning")
    parser.add_argument("--listen", action="store_true", help="Create or reuse a synchronized Kokoro reader")
    parser.add_argument("--open", action="store_true", help="Open the reader in your browser; implies --listen")
    parser.add_argument("--play", action="store_true", help="Play the matched CKE summary in this terminal (Ctrl+C stops playback)")
    parser.add_argument("--buffered", action="store_true", help="with --play, wait for the complete WAV before playback")
    args = parser.parse_args()
    if args.buffered and not args.play:
        parser.error("--buffered requires --play")
    if (args.pane_window is None) != (args.pane_shell is None):
        parser.error("--pane-window and --pane-shell must be used together")
    if args.wait < 0 or args.wait > 3600:
        parser.error("--wait must be between 0 and 3600 seconds")
    if not args.list and not (args.id or args.pane_window is not None):
        parser.error("Select --id or --pane-window/--pane-shell; use --list to see requests")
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
            live = args.play and not args.buffered
            page, built = build_or_reuse_reader(record, completed, play=live)
            print(f"Reader: {page} ({'newly synthesized' if built else 'unchanged, reused'})")
            if args.play and (not built or not live):
                wav = reader_audio(page)
                if not wav.is_file():
                    raise ValueError("The saved reader audio is missing")
                subprocess.run(["pw-play", str(wav)], check=True)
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
