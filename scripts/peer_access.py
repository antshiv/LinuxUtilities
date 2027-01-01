"""Explicit service access to directory peers via the pinned WireGuard hub."""
import argparse
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess as sp
import sys
import time

from compute_nodes import OPTIONS, PROFILE, profile, route, save_settings
from vpn_devices import devices
from vpn_directory import NAME

STORE = PROFILE.parent / "peer-access"
UNITS = Path.home() / ".config/systemd/user"
SCRIPT = Path(__file__).resolve()
SERVICES = {"gitea": 3300, "cke": 11434}
ERRORS = (OSError, ValueError, KeyError, TypeError, sp.SubprocessError, http.client.HTTPException)


def check_peer(data, rows, name, addr, local):
    hub = ipaddress.IPv4Address(data["hub"])
    ip = ipaddress.IPv4Address(addr)
    if (not re.fullmatch(NAME, name) or ip == hub or addr in local
            or not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified
            or ip not in ipaddress.IPv4Network(f"{hub}/16", strict=False)):
        raise ValueError("Select a different VPN peer in the hub network.")
    matches = [r for r in rows if r["ip"] == addr or r["name"].lower() == name.lower()]
    if (len(matches) != 1 or matches[0]["role"] != "peer"
            or matches[0]["ip"] != addr or matches[0]["name"] != name):
        raise ValueError("Peer missing, renamed or reassigned. Refresh the directory.")


def verified(grant):
    data = profile()
    if any(data[k] != grant[k] for k in ("interface", "hub")):
        raise ValueError("VPN profile changed. Revoke and approve access again.")
    route(data)
    info = json.loads(sp.check_output(
        ["ip", "-j", "-4", "addr", "show", "dev", data["interface"]], timeout=4))
    local = {a["local"] for a in info[0]["addr_info"]}
    check_peer(data, devices(data), grant["name"], grant["ip"], local)


def known_aliases(path=None):
    """Offer literal local aliases only. Do not run ssh -G during discovery."""
    path = path or Path.home() / ".ssh/config"
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    result = set()
    for line in lines:
        fields = line.split("#", 1)[0].split()
        if fields and fields[0].lower() == "host":
            result.update(a for a in fields[1:] if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", a))
    return sorted(result)


def identity(alias):
    # Only resolve aliases explicitly selected by the local user. Build a clean
    # connection below, without inheriting forwards, proxies or local commands.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", alias):
        raise ValueError("Enter a trusted SSH alias.")
    lines = sp.check_output(["ssh", "-G", alias], stdin=sp.DEVNULL, stderr=sp.DEVNULL,
                            text=True, timeout=5).splitlines()
    config = dict(line.split(" ", 1) for line in lines if " " in line)
    host = config.get("hostkeyalias", config["hostname"])
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", host):
        raise ValueError("Invalid host key alias")
    args = ["-F", "/dev/null", *OPTIONS, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "HostKeyAlias=" + host, "-o", "User=" + config["user"],
            "-o", "Port=" + str(int(config["port"]))]
    for line in lines:
        if line.startswith("identityfile "):
            args += ["-i", line.split(" ", 1)[1]]
    return args


def command(g, action):
    jump = ["ssh", *identity(g["hub_alias"]), "-B", g["interface"],
            "-W", "%h:%p", g["hub"]]
    opts = [*identity(g["peer_alias"]), "-o", "ProxyCommand=" + shlex.join(jump)]
    if action in ("ssh", "sftp"):
        return [action, *opts, g["ip"]]
    remote = SERVICES[action]
    target = g["ip"] if action == "gitea" else "127.0.0.1"
    return ["ssh", *opts, "-NT", "-o", "ExitOnForwardFailure=yes", "-L",
            f"127.0.0.1:{g['port']}:{target}:{remote}", g["ip"]]


def key(addr, service):
    if service not in SERVICES:
        raise ValueError("Unsupported persistent service")
    return f"{ipaddress.IPv4Address(addr)}-{service}"


def unit(k):
    if not re.fullmatch(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}-(gitea|cke)", k):
        raise ValueError("Invalid access ID")
    return f"linuxutilities-peer-{k}.service"


def ctl(*args, check=True):
    return sp.run(["systemctl", "--user", *args], text=True, capture_output=True,
                  timeout=25, check=check)


def state(k):
    return ctl("is-active", unit(k), check=False).stdout.strip() or "inactive"


def grants():
    return [json.loads(p.read_text()) for p in sorted(STORE.glob("*.json"))]


def lock():
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = (STORE / ".lock").open("a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def revoke(k):
    with lock():
        service = unit(k)
        path = UNITS / service
        record = STORE / (k + ".json")
        if not record.is_file():
            raise ValueError("No saved approval for this service.")
        if path.exists():
            ctl("disable", "--now", service)
            path.unlink()
            ctl("daemon-reload")
        record.unlink()


def enable(g):
    k = key(g["ip"], g["service"])
    service = unit(k)
    verified(g)
    command(g, g["service"])
    if not 1024 <= g["port"] <= 65535:
        raise ValueError("Choose a local port from 1024 to 65535.")
    with lock():
        UNITS.mkdir(parents=True, exist_ok=True)
        path = UNITS / service
        record = STORE / (k + ".json")
        if path.exists() or record.exists() or any(a["port"] == g["port"] for a in grants()):
            raise ValueError("Service or port already approved. Revoke the old entry first.")
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", g["port"]))
        script = str(SCRIPT).replace("%", "%%").replace("$", "$$").replace("\\", "\\\\").replace('"', '\\"')
        save_settings(record, g)
        try:
            with path.open("x") as f:
                f.write(f"""[Unit]
Description=LinuxUtilities approved VPN service {k}
StartLimitIntervalSec=0
[Service]
Type=notify
ExecStart=/usr/bin/python3 "{script}" run {k}
Restart=on-failure
RestartSec=20s
TimeoutStartSec=45s
TimeoutStopSec=5s
UMask=0077
[Install]
WantedBy=default.target
""")
            ctl("daemon-reload")
            ctl("enable", service)
            ctl("start", "--no-block", service)
        except Exception:
            ctl("disable", "--now", service, check=False)
            path.unlink(missing_ok=True)
            record.unlink(missing_ok=True)
            raise


def ready(g):
    conn = http.client.HTTPConnection("127.0.0.1", g["port"], timeout=3)
    try:
        conn.request("HEAD", "/")
        return conn.getresponse().status < 500
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def serve(k):
    unit(k)
    record = STORE / (k + ".json")
    g = json.loads(record.read_text())
    if key(g["ip"], g["service"]) != k:
        raise ValueError("Approval mismatch")
    verified(g)
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", g["port"]))
    with sp.Popen(command(g, g["service"]), stdin=sp.DEVNULL) as child:
        try:
            for _ in range(30):
                if child.poll() is not None:
                    raise ValueError("SSH exited. Check trusted host keys and forwarding access.")
                if ready(g) and child.poll() is None:
                    break
                time.sleep(.4)
            else:
                raise ValueError("The selected HTTP service did not respond.")
            address = os.environ["NOTIFY_SOCKET"]
            if address.startswith("@"):
                address = "\0" + address[1:]
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
                notify.sendto(b"READY=1", address)
            while True:
                try:
                    child.wait(timeout=30)
                    raise ValueError("SSH connection closed.")
                except sp.TimeoutExpired:
                    if json.loads(record.read_text()) != g:
                        raise ValueError("Approval changed")
                    verified(g)
                    if not ready(g):
                        raise ValueError("Service unavailable")
        finally:
            if child.poll() is None:
                child.terminate()


def browser(g, path):
    if not path.startswith("/") or path.startswith("//") or any(c in path for c in "\r\n\\"):
        raise ValueError("Use a path on the approved service.")
    k = key(g["ip"], g["service"])
    if state(k) != "active" or not ready(g):
        raise ValueError("Waiting for a verified connection. Check peer status.")
    verified(g)
    chrome = next((shutil.which(c) for c in ("google-chrome", "chromium", "chromium-browser")
                   if shutil.which(c)), None)
    if chrome and g["service"] == "gitea":
        origin = g["ip"] + ":3300"
        return [chrome, "--no-first-run", "--no-default-browser-check", "--no-proxy-server",
                "--user-data-dir=" + str(STORE / ("browser-" + k + "-" + str(g["port"]))),
                f"--host-resolver-rules=MAP {origin} 127.0.0.1:{g['port']}",
                "http://" + origin + path]
    return ["xdg-open", f"http://127.0.0.1:{g['port']}" + path]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    for action in ("enable", "ssh", "sftp"):
        p = sub.add_parser(action)
        p.add_argument("peer")
        p.add_argument("--hub-alias", required=True)
        p.add_argument("--peer-alias", required=True)
        if action == "enable":
            p.add_argument("service", choices=SERVICES)
            p.add_argument("--port", type=int)
    for action in ("revoke", "open", "run"):
        p = sub.add_parser(action)
        p.add_argument("id")
        if action == "open":
            p.add_argument("path", nargs="?", default="/")
    args = parser.parse_args()
    if args.action == "run":
        return serve(args.id)
    if args.action == "status":
        for g in grants():
            k = key(g["ip"], g["service"])
            print(k, g["name"], state(k), f"http://127.0.0.1:{g['port']}")
        return
    if args.action == "revoke":
        return revoke(args.id)
    if args.action == "open":
        unit(args.id)
        g = json.loads((STORE / (args.id + ".json")).read_text())
        return sp.Popen(browser(g, args.path), start_new_session=True)
    data = profile()
    matches = [r for r in devices(data) if r["name"].lower() == args.peer.lower()]
    if len(matches) != 1:
        raise ValueError("Choose an unambiguous peer from the current directory.")
    r = matches[0]
    g = dict(name=r["name"], ip=r["ip"], hub=data["hub"], interface=data["interface"],
             hub_alias=args.hub_alias, peer_alias=args.peer_alias)
    if args.action == "enable":
        g.update(service=args.service, port=args.port if args.port is not None else SERVICES[args.service])
        enable(g)
        print("Approved. Check linuxutilities peer status for connection state.")
    else:
        verified(g)
        os.execvp(args.action, command(g, args.action))


if __name__ == "__main__":
    try:
        main()
    except ERRORS as exc:
        sys.exit(str(exc))
