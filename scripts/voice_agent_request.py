#!/usr/bin/env python3
"""Chat with a new or saved read-only Codex session from a terminal."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

from voice_agent import VoiceError, ask_agent


def read_prompt(explicit_text, stream):
    if explicit_text is not None:
        prompt = explicit_text.strip()
    elif stream.isatty():
        prompt = input("Ask the read-only agent: ").strip()
    else:
        prompt = stream.read(501).strip()
    if not 0 < len(prompt) <= 500:
        raise ValueError("Request must contain 1 to 500 characters")
    return prompt


def saved_sessions(repo):
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    base = home / "sessions"
    if not base.is_dir():
        return []
    sessions = []
    for path in base.rglob("rollout-*.jsonl"):
        try:
            with path.open(encoding="utf-8") as stream:
                record = json.loads(stream.readline())
            metadata = record.get("payload", {})
            session_id = metadata.get("id") or metadata.get("session_id")
            cwd = metadata.get("cwd")
            source = metadata.get("source")
            if (record.get("type") != "session_meta" or
                    not isinstance(session_id, str) or
                    not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id) or
                    not isinstance(cwd, str) or Path(cwd).resolve() != repo.resolve() or
                    source not in {"exec", "cli"}):
                continue
            sessions.append((path.stat().st_mtime, session_id, source))
        except (OSError, ValueError, TypeError):
            continue
    sessions.sort(reverse=True)
    titles = {}
    database = home / "state_5.sqlite"
    if database.is_file():
        try:
            with sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=1) as connection:
                titles = {session_id: title for session_id, title in connection.execute(
                    "SELECT id, title FROM threads WHERE cwd = ?", (str(repo.resolve()),)
                ) if isinstance(title, str)}
        except (OSError, sqlite3.Error):
            pass
    return [(modified, session_id, source, clean_title(titles.get(session_id, "")))
            for modified, session_id, source in sessions]


def clean_title(value):
    title = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    title = re.sub(r"\b(?:antsand_|sk-|whsec_|pk_test_|pk_live_)[A-Za-z0-9_-]{12,}",
                   "[redacted key]", title, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", title).strip()[:72]


def choose_session(sessions):
    print("\nSaved sessions for this project (not live Terminator panes):")
    print("  0  Start a new conversation")
    for number, (modified, session_id, source, title) in enumerate(sessions[:8], 1):
        when = datetime.fromtimestamp(modified).strftime("%b %d %H:%M")
        print(f"  {number}  {when}  {source:<4}  {title or '(untitled)'}  [{session_id[:8]}]")
    while True:
        choice = input("Choose 0-8 [0]: ").strip() or "0"
        if choice.isdigit() and 0 <= int(choice) <= min(8, len(sessions)):
            return None if choice == "0" else sessions[int(choice) - 1][1]
        print("Choose one of the displayed numbers.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(),
                        help="Project to filter sessions by; defaults to the current directory")
    parser.add_argument("--text", help="Ask one question and exit")
    parser.add_argument("--list", action="store_true", help="List saved sessions for this project, then exit")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--new", action="store_true", help="Start a new conversation without the picker")
    choice.add_argument("--resume", metavar="SESSION_ID", help="Resume one saved conversation by exact ID")
    args = parser.parse_args()
    if not args.repo.is_dir():
        parser.error("Project directory does not exist")
    sessions = saved_sessions(args.repo)
    if args.list:
        print(f"Saved Codex sessions in {args.repo.resolve()}:")
        for modified, session_id, source, title in sessions[:20]:
            print(f"  {datetime.fromtimestamp(modified):%Y-%m-%d %H:%M}  {source:<4}  {session_id}  {title or '(untitled)'}")
        return 0
    try:
        if args.resume:
            thread_id = args.resume
            if thread_id not in {entry[1] for entry in sessions}:
                parser.error("--resume must name a saved session from this project; use --list")
        elif args.new or not sys.stdin.isatty():
            thread_id = None
        else:
            thread_id = choose_session(sessions)
        os.chdir(args.repo)
        print(f"\n{'Resuming' if thread_id else 'Starting'} a read-only Codex conversation in {args.repo.resolve()}.", flush=True)
        if thread_id:
            print(f"Session: {thread_id}", flush=True)
        print("This does not send to a live Terminator pane or this chat.", flush=True)
        if args.text is None and sys.stdin.isatty():
            print("Type quit to finish. Do not resume a conversation still active in another Codex window.", flush=True)
        with tempfile.TemporaryDirectory(prefix="linuxutils-agent-") as directory:
            while True:
                if args.text is None and sys.stdin.isatty():
                    prompt = input("Ask the read-only agent: ").strip()
                    if prompt.lower() in {"quit", "exit", "q"}:
                        return 0
                    if not prompt:
                        continue
                    prompt = read_prompt(prompt, sys.stdin)
                else:
                    prompt = read_prompt(args.text, sys.stdin)
                print("Agent is working...", flush=True)
                answer, thread_id = ask_agent(prompt, args.repo, Path(directory) / "answer.txt", thread_id)
                print("\nAgent answer:\n")
                print(answer)
                if thread_id:
                    print(f"\nSession: {thread_id}", flush=True)
                if args.text is not None or not sys.stdin.isatty():
                    return 0
    except (ValueError, VoiceError, OSError, KeyboardInterrupt, EOFError) as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
