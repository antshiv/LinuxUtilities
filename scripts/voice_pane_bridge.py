#!/usr/bin/env python3
"""Explicit, text-only delivery to a listening Terminator pane. Never executes text."""

import argparse
import os
from pathlib import Path
import re
import socket
import struct
import sys


MAX_BYTES = 4096


def socket_path(terminal_id):
    match = re.fullmatch(r"urn:uuid:([0-9a-fA-F-]{36})", terminal_id or "")
    if not match:
        raise ValueError("Invalid Terminator pane ID")
    base = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "linuxutilities-pane-bridge"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if base.stat().st_uid != os.getuid() or base.stat().st_mode & 0o077:
        raise PermissionError("Pane bridge directory must be private to this user")
    return base / f"{match.group(1).lower()}.sock"


def receive_exact(conn, count):
    data = bytearray()
    while len(data) < count:
        chunk = conn.recv(count - len(data))
        if not chunk:
            raise ConnectionError("Sender closed before message was complete")
        data.extend(chunk)
    return bytes(data)


def listen(terminal_id, *, once=False):
    path = socket_path(terminal_id)
    if path.exists():
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(0.3)
                probe.connect(str(path))
            raise RuntimeError("A receiver is already listening in this pane")
        except (ConnectionRefusedError, FileNotFoundError, socket.timeout):
            path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        os.chmod(path, 0o600)
        server.listen(2)
        print(f"Pane receiver ready: {terminal_id}. Text will be displayed, not executed.", flush=True)
        try:
            while True:
                conn, _ = server.accept()
                with conn:
                    try:
                        conn.settimeout(3)
                        peer_pid, peer_uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                        if peer_uid != os.getuid():
                            continue
                        size = struct.unpack("!I", receive_exact(conn, 4))[0]
                        if not 0 < size <= MAX_BYTES:
                            continue
                        message = receive_exact(conn, size).decode("utf-8", errors="replace")
                        print(f"\n[LinuxUtilities message from PID {peer_pid}]\n{message}\n", flush=True)
                        conn.sendall(b"RECEIVED")
                    except (OSError, ConnectionError):
                        continue
                if once:
                    return
        finally:
            path.unlink(missing_ok=True)


def send(terminal_id, text):
    encoded = text.encode("utf-8")
    if not 0 < len(encoded) <= MAX_BYTES:
        raise ValueError("Message must be 1 to 4096 UTF-8 bytes")
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        client.connect(str(socket_path(terminal_id)))
        client.sendall(struct.pack("!I", len(encoded)) + encoded)
        if client.recv(16) != b"RECEIVED":
            raise ConnectionError("Pane did not acknowledge the message")
    print("RECEIVED")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    receiver = sub.add_parser("listen", help="Display incoming text in this Terminator pane")
    receiver.add_argument("--once", action="store_true")
    sender = sub.add_parser("send", help="Send stdin text to an active pane receiver")
    sender.add_argument("--uuid", required=True)
    args = parser.parse_args()
    try:
        if args.action == "listen":
            terminal_id = os.environ.get("TERMINATOR_UUID")
            if not terminal_id:
                raise RuntimeError("Run the receiver inside a Terminator pane")
            listen(terminal_id, once=args.once)
        else:
            send(args.uuid, sys.stdin.read(MAX_BYTES + 1))
    except (OSError, ValueError, RuntimeError, ConnectionError) as exc:
        print(f"Pane bridge: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
