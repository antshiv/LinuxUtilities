#!/usr/bin/python3 -I
"""Single-hub WireGuard inventory and local sudo administration. IPv4 /32 peers only."""

import argparse
import base64
import fcntl
import html
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.parse import urlsplit

CONFIG = Path("/etc/wireguard/linuxutilities-directory.json")
SNAP = Path("/run/linuxutilities-vpn/devices.json")
NAME = r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}"


def run(*args):
    return subprocess.check_output(args, text=True, timeout=6).strip()


def atomic(path, text, mode):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    tmp.chmod(mode)
    tmp.replace(path)


def parts(text):
    return re.split(r"(?m)(?=^\[Peer\]\s*$)", text)


def peers(text):
    result = {}
    for block in parts(text)[1:]:
        keys = re.findall(r"(?m)^PublicKey\s*=\s*(\S+)\s*$", block)
        addresses = re.findall(r"(?m)^AllowedIPs\s*=\s*(\S+)\s*$", block)
        names = re.findall(r"(?m)^# (" + NAME + r")\s*$", block)
        if (
            len(keys) != 1
            or len(addresses) != 1
            or not addresses[0].endswith("/32")
            or keys[0] in result
        ):
            raise ValueError("Expected one unique key and one /32 per peer")
        addr = str(ipaddress.IPv4Interface(addresses[0]).ip)
        if any(ip == addr for _, ip in result.values()):
            raise ValueError("Duplicate address")
        result[keys[0]] = (names[0] if names else "Device", addr)
    return result


def inventory(c, text):
    dev = c["interface"]
    times = dict(
        line.split()
        for line in run("wg", "show", dev, "latest-handshakes").splitlines()
    )
    configured = peers(text)
    live = dict(
        line.split() for line in run("wg", "show", dev, "allowed-ips").splitlines()
    )
    if live != {k: ip + "/32" for k, (_, ip) in configured.items()}:
        raise ValueError("Live peers differ from the saved profile")
    rows = [dict(name=c["name"], ip=c["hub"], role="hub", seen=0)]
    for key, (name, ip) in configured.items():
        rows.append(dict(name=name, ip=ip, role="peer", seen=int(times.get(key, 0))))
    return dict(updated=int(time.time()), devices=rows)


def change(c, conf, text, args):
    existing = peers(text)
    dev = c["interface"]
    if not re.fullmatch(NAME, args.name):
        raise ValueError("Invalid device name")
    key = args.key
    if args.action == "remove" and not key:
        key = next((k for k, v in existing.items() if v == (args.name, args.ip)), "")
    if len(base64.b64decode(key, validate=True)) != 32:
        raise ValueError("Invalid public key")
    subnet = ipaddress.IPv4Network(c["network"])
    if args.action == "add":
        if key in existing or key == run("wg", "show", dev, "public-key"):
            raise ValueError("Already enrolled")
        if args.name.lower() in [n.lower() for n, _ in existing.values()] + [
            c["name"].lower()
        ]:
            raise ValueError("Name already taken")
        address = ipaddress.IPv4Address(args.ip)
        if (
            address not in subnet
            or address in (subnet.network_address, subnet.broadcast_address)
            or args.ip in [c["hub"]] + [ip for _, ip in existing.values()]
        ):
            raise ValueError("Unavailable address")
        if any(
            line and not line.startswith("default ")
            for line in run("ip", "-4", "route", "show", "match", args.ip).splitlines()
        ):
            raise ValueError("Conflicting route")
        updated = (
            text.rstrip()
            + f"\n\n[Peer]\n# {args.name}\nPublicKey = {key}\nAllowedIPs = {args.ip}/32\n"
        )
    else:
        if existing.get(key) != (args.name, args.ip) or args.ip in c["protected"]:
            raise ValueError("Unknown or protected device")
        chunks = parts(text)
        updated = chunks[0] + "".join(b for b in chunks[1:] if key not in peers(b))
    peers(updated)
    atomic(conf.with_suffix(".previous"), text, 0o600)
    atomic(conf, updated, 0o600)
    try:
        if args.action == "add":
            run("wg", "set", dev, "peer", key, "allowed-ips", args.ip + "/32")
            run("ip", "route", "add", args.ip + "/32", "dev", dev)
        else:
            run("wg", "set", dev, "peer", key, "remove")
            subprocess.run(
                ["ip", "route", "del", args.ip + "/32", "dev", dev], check=False
            )
    except Exception:
        atomic(conf, text, 0o600)
        if args.action == "add":
            subprocess.run(["wg", "set", dev, "peer", key, "remove"])
        raise
    return updated


def render(data):
    now = int(time.time())
    stale = now - data["updated"] > 100
    cards = []
    for row in data["devices"]:
        addr = str(ipaddress.IPv4Address(row["ip"]))
        age = max(0, now - row["seen"])
        if stale:
            status = "Status expired"
        elif row["role"] == "hub":
            status = "VPN hub"
        elif not row["seen"]:
            status = "Awaiting first handshake"
        elif age <= 180:
            status = "Recent handshake"
        else:
            status = f"Last handshake {age // 60} min ago"
        style = "on" if status in ("VPN hub", "Recent handshake") else ""
        label = html.escape(row["name"])
        action = (
            f'<a href="ssh://{addr}">SSH</a>' if row["role"] == "hub" else "via hub"
        )
        cards.append(
            f'<article><div><small class="{style}">{status}</small><h2>{label}</h2><code>{addr}</code></div><aside>{action}</aside></article>'
        )
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="45"><title>VPN devices</title>
<style>body{font:16px system-ui;background:#101a2a;color:#eff6ff;margin:24px auto;max-width:580px;padding:0 16px}
article{display:flex;align-items:center;justify-content:space-between;padding:16px 20px;background:#1c2b42;border-radius:14px;margin:10px 0}
h2{margin:4px 0;font-size:21px}small,aside,p{color:#b9cbe0}code{font-size:17px;user-select:all}.on,b{color:#72e6c9}a{background:#72e6c9;color:#122337;text-decoration:none;padding:10px 16px;border-radius:8px}</style>
<b>LinuxUtilities / WireGuard</b><h1>VPN devices</h1><p>Tap an address to select it. Use the hub as an SSH jump host for other machines. A recent handshake indicates VPN activity, not SSH availability.</p>"""
        + "".join(cards)
        + "</html>"
    )


class Directory(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if (
            self.headers.get("Host") != self.server.expected
            or self.client_address[0] not in self.server.clients
        ):
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path not in ("/", "/devices.json"):
            return self.send_error(404)
        data = json.loads(SNAP.read_text())
        payload = (render(data) if path == "/" else json.dumps(data)).encode()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8" if path == "/" else "application/json",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def serve(dev, hub):
    class Server(http.server.ThreadingHTTPServer):
        def get_request(self):
            conn, addr = super().get_request()
            conn.settimeout(5)
            self.clients = {
                r["ip"]
                for r in json.loads(SNAP.read_text())["devices"]
                if r["role"] == "peer"
            }
            return conn, addr

    with Server((hub, 8787), Directory, bind_and_activate=False) as server:
        server.expected = hub + ":8787"
        server.socket.setsockopt(
            socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode() + b"\0"
        )
        server.server_bind()
        server.server_activate()
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["serve", "snapshot", "list", "add", "remove"]
    )
    for arg in ("name", "ip", "key"):
        parser.add_argument(arg, nargs="?")
    args = parser.parse_args()
    if args.action == "serve":
        return serve(args.name, args.ip)
    os.umask(0o077)
    c = json.loads(CONFIG.read_text())
    dev = c["interface"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", dev):
        raise ValueError("Invalid interface")
    conf = Path("/etc/wireguard") / (dev + ".conf")
    with open("/run/linuxutilities-directory.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        text = conf.read_text()
        data = inventory(c, text)
        if args.action in ("add", "remove"):
            text = change(c, conf, text, args)
            data = inventory(c, text)
        if args.action == "list":
            print(json.dumps({ip: key for key, (_, ip) in peers(text).items()}))
            return
        SNAP.parent.mkdir(exist_ok=True)
        SNAP.parent.chmod(0o755)
        atomic(SNAP, json.dumps(data), 0o644)
        if args.action != "snapshot":
            print("Updated", args.name, args.ip)


if __name__ == "__main__":
    main()
