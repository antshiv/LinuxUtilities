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
import stat
import subprocess as sp
import sys
import time

CONFIG = Path("/etc/wireguard/linuxutilities.json")
HELPER = Path("/usr/local/libexec/linuxutilities-wireguard")
STATE = Path("/run/linuxutilities-wireguard.json")
UNIT = Path("/etc/systemd/system/linuxutilities-wireguard")
MODES = ("auto", "lan", "vpn", "off")


def installed():
    # Older installers created /usr/local/libexec with root-only traversal.
    # Check the system unit without changing permissions on that shared directory.
    try:
        return stat.S_ISREG(HELPER.stat().st_mode)
    except PermissionError:
        unit = UNIT.with_suffix(".service")
        try:
            return unit.stat().st_uid == 0 and (
                f"ExecStart={HELPER} check" in unit.read_text().splitlines()
            )
        except OSError:
            return False
    except OSError:
        return False


def run(*args):
    return sp.check_output(args, text=True, timeout=25).strip()


def public_endpoint(value):
    """Validate literals or an ASCII DNS name without doing DNS at import time."""
    if not isinstance(value, str):
        raise ValueError("Expected a public IPv4 address or DNS name")
    try:
        ip = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError:
        labels = value.split(".")
        if (len(value) > 253 or len(labels) < 2 or not re.fullmatch(r"[a-zA-Z]{2,63}", labels[-1])
                or any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                       for label in labels)):
            raise ValueError("Use a public IPv4 address or a DNS name without a port")
        return None
    if not ip.is_global or ip.is_multicast:
        raise ValueError("Expected a public IPv4 address")
    return str(ip)


def resolve_public(value):
    literal = public_endpoint(value)
    if literal:
        return literal
    for row in socket.getaddrinfo(value + ".", None, socket.AF_INET, socket.SOCK_DGRAM):
        ip = ipaddress.IPv4Address(row[4][0])
        if ip.is_global and not ip.is_multicast:
            return str(ip)
    raise ValueError("No public IPv4 address for the VPN endpoint")


def validate(c):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", c["interface"]):
        raise ValueError("Invalid interface")
    if c["vpn"] != "":
        public_endpoint(c["vpn"])
    elif c["mode"] == "vpn":
        raise ValueError("This network is LAN-only")
    for key in ("lan", "hub"):
        ip = ipaddress.IPv4Address(c[key])
        if ip.is_multicast or ip.is_loopback or ip.is_unspecified or ip.is_link_local:
            raise ValueError("Invalid endpoint")
        if ip.is_global:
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


def reachable(c, port=22):
    try:
        with socket.socket() as sock:
            sock.settimeout(2)
            sock.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_BINDTODEVICE,
                c["interface"].encode() + b"\0",
            )
            sock.connect((c["hub"], port))
            return True
    except OSError:
        return False


def choices(mode, local, current):
    if mode != "auto":
        return [mode]
    if not local:
        return ["vpn"]
    return ["lan", "vpn"] if current != "vpn" else ["vpn", "lan"]


def handshake(c):
    fields = run("wg", "show", c["interface"], "latest-handshakes").split()
    if len(fields) != 2 or fields[0] != c["peer"]:
        raise ValueError("Unexpected WireGuard peer")
    return int(fields[1])


def stale(stamp, now):
    return not stamp or now - stamp > 180


def previous_state(c):
    try:
        state = json.loads(STATE.read_text())
        if isinstance(state, dict) and state.get("interface") == c["interface"]:
            return state
    except (OSError, ValueError):
        pass
    return {}


def retry_socket(c, previous, now, stamp):
    # Only renew a dedicated roaming client's ephemeral UDP socket.
    # Avoid moving working tunnels or overriding a fixed ListenPort.
    if (
        c["mode"] != "auto"
        or (not stale(stamp, now) and previous.get("directory") is not False)
        or previous.get("failures", 0) < 2
        or now - previous.get("renewed", 0) < 300
    ):
        return False
    config = Path("/etc/wireguard", c["interface"] + ".conf").read_text()
    if re.search(r"(?im)^\s*ListenPort\s*=", config):
        return False
    run("wg", "set", c["interface"], "listen-port", "0")
    return True


def switch(c, health=None):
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
    endpoints = {"lan": f"{c['lan']}:{c['port']}"}
    if c["vpn"] and public_endpoint(c["vpn"]):
        endpoints["vpn"] = f"{c['vpn']}:{c['port']}"
    old = run("wg", "show", dev, "endpoints").split()[1]
    current = next((k for k, v in endpoints.items() if v == old), None)
    route = json.loads(run("ip", "-j", "-4", "route", "get", c["lan"]))[0]
    local = "gateway" not in route and route.get("dev") != dev
    previous = previous_state(c)
    changed = (previous.get("network"), previous.get("uplink")) != (
        route.get("prefsrc"),
        route.get("dev"),
    )
    if health is not None:
        now = int(time.time())
        stamp = handshake(c)
        health.update(
            network=route.get("prefsrc"),
            uplink=route.get("dev"),
            handshake=stamp,
            renewed=previous.get("renewed", 0),
            failures=previous.get("failures", 0) + 1,
        )
        if previous.get("failures", 0) >= 2:
            if reachable(c) or reachable(c, 8787):
                previous["directory"] = True
                previous["failures"] = 0
        if previous.get("failures", 0) >= 2 and retry_socket(c, previous, now, stamp):
            health["renewed"] = now
            changed = True
    if c["mode"] == "auto" and changed:
        current = None
    probe_name = "directory" if c.get("directory_probe") else "SSH"
    if health is not None and c.get("directory_probe"):
        health["directory_probe"] = True
    candidates = choices(c["mode"], local, current) if c["vpn"] else ["lan"]
    for key in candidates:
        if key == "vpn" and key not in endpoints:
            try:
                endpoints[key] = f"{resolve_public(c['vpn'])}:{c['port']}"
            except (OSError, ValueError):
                continue
            if old == endpoints[key] and not changed:
                current = key
        # Reapply after a failed check even when roaming kept the same IP.
        if key != current or previous.get("failures", 0):
            run("wg", "set", dev, "peer", peer, "endpoint", endpoints[key])
        for attempt in range(2):
            if (reachable(c, 8787) if c.get("directory_probe") else reachable(c)):
                if health is not None:
                    health.update(failures=0, handshake=handshake(c))
                    health.pop("directory", None)
                return key
            if not attempt:
                time.sleep(0.5)
        if health is not None:
            health["handshake"] = handshake(c)
            if health["handshake"] > stamp or (
                key == current and not stale(health["handshake"], int(time.time()))
            ):
                health["directory"] = reachable(c, 8787)
                if (
                    not health["directory"]
                    and c["mode"] == "auto"
                    and local
                    and previous.get("failures", 0) >= 2
                ):
                    continue
                health["endpoint"] = key
                raise RuntimeError(
                    f"Recent WireGuard handshake but hub {probe_name} did not respond"
                )
    if health is not None and "directory" not in health:
        health["directory"] = False
    if old != "(none)":
        run("wg", "set", dev, "peer", peer, "endpoint", old)
    raise RuntimeError(f"Hub {probe_name} unreachable. Previous endpoint restored.")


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
OnUnitActiveSec=15s
AccuracySec=1s
[Install]
WantedBy=timers.target
""",
        0o644,
    )
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", UNIT.name + ".timer")
    run("systemctl", "restart", UNIT.name + ".timer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "upgrade", "check", *MODES))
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
        if args.action == "upgrade":
            if c["mode"] == "off":
                parser.error("Reconnect the managed interface before upgrading")
            install(c)
        if args.action in MODES:
            validate(dict(c, mode=args.action))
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
            result["link"] = switch(c, result)
            print("WireGuard", result["link"])
        except RuntimeError as exc:
            if args.action not in ("check", "upgrade", "install") or "handshake" not in result:
                raise
            print(str(exc), "Retrying automatically.")
        finally:
            result["checked"] = int(time.time())
            write(STATE, json.dumps(result), 0o644)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
