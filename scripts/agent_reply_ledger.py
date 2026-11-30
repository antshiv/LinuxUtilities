"""Private request-specific return paths for local Terminator agent summaries."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from datetime import datetime, timezone
import uuid


def state_root():
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return base / "linuxutilities" / "agent-replies"


def _slug(value):
    if "|" in value:
        value = value.rsplit("|", 1)[1]
    elif "Workspace/" in value:
        value = value.rsplit("Workspace/", 1)[1].split("/", 1)[0]
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value[:48] or "terminator"


def new_request(target, workspace=None):
    window_id, pane_id, window_number, shell_label = target
    if not re.fullmatch(r"urn:uuid:[0-9a-fA-F-]{36}", pane_id):
        raise ValueError("Target has no stable Terminator pane UUID")
    request_id = "voice-" + uuid.uuid4().hex
    summary_root = (Path(workspace).resolve() / ".codex_local" / "agent-replies"
                    if workspace is not None else state_root())
    path = summary_root / _slug(shell_label) / pane_id.removeprefix("urn:uuid:") / f"{request_id}.txt"
    return {
        "id": request_id, "window_id": window_id, "pane_id": pane_id,
        "target": f"{window_number}, {shell_label}",
        "summary_path": str(path), "summary_root": str(summary_root),
        "created_ns": time.time_ns(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "delivery": "confirmed_not_typed", "reader_hash": None, "reader_path": None,
    }


def summary_instruction(record):
    return (
        f"Accessibility return path for this request: when finished, write a concise plain-text summary "
        f"to {record['summary_path']}. Start it with the exact lines "
        f"'Request ID: {record['id']}' and 'Status: complete', then a blank line and your summary. "
        "Use two or three short sentences for speech. Say what changed, what you checked, and any blocker or decision needed. Write a temporary file in that directory and atomically rename it "
        "to the requested path only when complete. Do not replace another request's file."
    )


def _read_unlocked(path):
    if not path.exists():
        return {"version": 1, "requests": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("requests"), list):
        raise ValueError("Invalid agent reply ledger")
    return data


def load_ledger():
    return _read_unlocked(state_root() / "ledger.json")


def update_ledger(change):
    root = state_root()
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    lock_path = root / "ledger.lock"
    with lock_path.open("a+") as lock:
        lock_path.chmod(0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger_path = root / "ledger.json"
        data = _read_unlocked(ledger_path)
        result = change(data)
        descriptor, temporary = tempfile.mkstemp(prefix=".ledger-", dir=root)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.chmod(temporary, 0o600)
            os.replace(temporary, ledger_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return result


def register_request(record):
    path = Path(record["summary_path"])
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    def add(data):
        if any(item.get("id") == record["id"] for item in data["requests"]):
            raise ValueError("Duplicate voice request ID")
        data["requests"].append(record)
    update_ledger(add)


def update_request(request_id, **changes):
    def update(data):
        matches = [item for item in data["requests"] if item.get("id") == request_id]
        if len(matches) != 1:
            raise ValueError("Voice request not found in ledger")
        matches[0].update(changes)
    update_ledger(update)


def completed_summary(record):
    path = Path(record["summary_path"])
    root = Path(record["summary_root"]).resolve()
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError("Summary path is outside the private reply directory")
    if not path.is_file():
        return None
    stat = path.stat()
    if stat.st_size > 32_768 or stat.st_mtime_ns + 2_000_000_000 < record["created_ns"]:
        raise ValueError("Summary is oversized or older than its request")
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    if (len(lines) < 4 or lines[0] != f"Request ID: {record['id']}" or
            lines[1] != "Status: complete" or lines[2].strip() or
            not "\n".join(lines[3:]).strip()):
        raise ValueError("Summary lacks the matching completed request envelope")
    body = "\n".join(lines[3:]).strip()
    return body, hashlib.sha256(body.encode("utf-8")).hexdigest()


def publish_latest_summary(record, body):
    """Keep one readable file per pane, even if an older request finishes later."""
    directory = state_root() / record["pane_id"].removeprefix("urn:uuid:")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = directory / "summary.txt"
    with (directory / ".summary.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # The file timestamp records the request time, not the synthesis time.
        if path.exists() and path.stat().st_mtime_ns > record["created_ns"]:
            return path
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as tmp:
            staged = Path(tmp.name)
            try:
                tmp.write(body + "\n")
                tmp.flush()
                os.utime(tmp.fileno(), ns=(record["created_ns"], record["created_ns"]))
                os.replace(staged, path)
            finally:
                staged.unlink(missing_ok=True)
    return path
