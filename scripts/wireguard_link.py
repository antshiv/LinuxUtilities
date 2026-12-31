#!/usr/bin/python3 -I
"""Roam a dedicated, preconfigured single-peer wg-quick interface."""

import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys
import time

CONFIG = Path("/etc/wireguard/linuxutilities.json")
HELPER = Path("/usr/local/libexec/linuxutilities-wireguard")
STATE = Path("/run/linuxutilities-wireguard.json")
UNIT = Path("/etc/systemd/system/linuxutilities-wireguard")
MODES = ("auto", "lan", "vpn", "off")


def run(*args):
    return sp.check_output(args, text=True, timeout=25).strip()


def validate(c):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", c["interface"]):
        raise ValueError("Invalid interface")
    for key in ("lan", "vpn", "hub"):
        ip = ipaddress.IPv4Address(c[key])
        if ip.is_multicast or ip.is_loopback or ip.is_unspecified or ip.is_link_local:
            raise ValueError("Invalid endpoint")
        if (key == "vpn") != ip.is_global:
            raise ValueError(
                "Expected private LAN and tunnel addresses and a public VPN endpoint"
            )
    if c["lan"] == c["hub"] or not 1 <= c["port"] <= 65535 or c["mode"] not in MODES:
        raise ValueError("Invalid link settings")
    if not re.fullmatch(r"[A-Za-z0-9+/]{43}=", c["peer"]):
        raise ValueError("Expected a WireGuard public key")


def write(path, content, mode=0o600):
    tmp = path.with_suffix(".new")
    tmp.write_text(content)
    tmp.chmod(mode)
    tmp.replace(path)


def reachable(c):
    try:
        with socket.socket() as sock:
            sock.settimeout(2)
            sock.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_BINDTODEVICE,
                c["interface"].encode() + b"\0",
            )
            sock.connect((c["hub"], 22))
            return True
    except OSError:
        return False


def choices(mode, local, current):
    if mode != "auto":
        return [mode]
    if not local:
        return ["vpn"]
    return ["lan", "vpn"] if current != "vpn" else ["vpn", "lan"]


def switch(c):
    dev, peer = c["interface"], c["peer"]
    service = f"wg-quick@{dev}.service"
    if c["mode"] == "off":
        run("systemctl", "stop", service)
        return "off"
    if not Path("/sys/class/net", dev).exists():
        run("systemctl", "start", service)
    if run("wg", "show", dev, "peers") != peer:
        raise ValueError("Refusing to change an unrelated or multi-peer interface")
    if run("wg", "show", dev, "allowed-ips").split() != [peer, c["hub"] + "/32"]:
        raise ValueError("Expected one pinned management route")
    if "dev " + dev + " " not in run("ip", "-4", "route", "get", c["hub"]) + " ":
        raise ValueError("WireGuard route missing")
    endpoints = {k: f"{c[k]}:{c['port']}" for k in ("lan", "vpn")}
    old = run("wg", "show", dev, "endpoints").split()[1]
    current = next((k for k, v in endpoints.items() if v == old), None)
    route = json.loads(run("ip", "-j", "-4", "route", "get", c["lan"]))[0]
    local = "gateway" not in route and route.get("dev") != dev
    if c["mode"] == "auto" and current == "vpn" and local and STATE.exists():
        previous = json.loads(STATE.read_text())
        if previous.get("network") != route.get("prefsrc"):
            current = None
    for key in choices(c["mode"], local, current):
        if key != current or key != choices(c["mode"], local, current)[0]:
            run("wg", "set", dev, "peer", peer, "endpoint", endpoints[key])
        for attempt in range(2):
            if reachable(c):
                return key
            time.sleep(0.5)
    if old != "(none)":
        run("wg", "set", dev, "peer", peer, "endpoint", old)
    raise RuntimeError("Hub SSH unreachable. Previous endpoint restored.")


def install(c):
    validate(c)
    if not Path("/etc/wireguard", c["interface"] + ".conf").is_file():
        raise ValueError("Configure the wg-quick interface first")
    if run("wg", "show", c["interface"], "peers") != c["peer"]:
        raise ValueError("Public key does not match the running peer")
    HELPER.parent.mkdir(parents=True, exist_ok=True)
    write(HELPER, Path(__file__).read_text(), 0o755)
    write(CONFIG, json.dumps(c))
    write(
        UNIT.with_suffix(".service"),
        f"""[Unit]
Description=LinuxUtilities WireGuard link check
After=network-online.target
[Service]
Type=oneshot
ExecStart={HELPER} check
ProtectHome=yes
ProtectSystem=strict
ReadWritePaths=/run
NoNewPrivileges=yes
PrivateTmp=yes
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW
""",
        0o644,
    )
    write(
        UNIT.with_suffix(".timer"),
        """[Unit]
Description=Recheck LinuxUtilities WireGuard when networks change
[Timer]
OnBootSec=25s
OnUnitActiveSec=45s
AccuracySec=5s
[Install]
WantedBy=timers.target
""",
        0o644,
    )
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", "--now", UNIT.name + ".timer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check", *MODES))
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Run with sudo")
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C")
    os.umask(0o077)
    with open("/run/linuxutilities-wireguard.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "install":
            if not args.profile:
                parser.error("Specify --profile")
            install(json.loads(args.profile.read_text()))
        c = json.loads(CONFIG.read_text())
        validate(c)
        if args.action in MODES:
            if (args.action == "off") != (c["mode"] == "off"):
                run(
                    "systemctl",
                    "disable" if args.action == "off" else "enable",
                    "wg-quick@" + c["interface"],
                )
            c["mode"] = args.action
            write(CONFIG, json.dumps(c))
        result = dict(
            interface=c["interface"],
            mode=c["mode"],
            link="offline",
            checked=int(time.time()),
        )
        try:
            result["link"] = switch(c)
            if result["link"] != "off":
                result["network"] = json.loads(
                    run("ip", "-j", "-4", "route", "get", c["lan"])
                )[0].get("prefsrc")
            print("WireGuard", result["link"])
        finally:
            write(STATE, json.dumps(result), 0o644)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
