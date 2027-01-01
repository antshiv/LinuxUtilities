#!/usr/bin/python3
"""View the VPN inventory or enroll and revoke a peer via a trusted hub."""

import base64
import ipaddress
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from compute_nodes import PROFILE, profile, ssh, terminal, route, save_settings, setup
from vpn_directory import NAME

ADMIN = "/usr/local/libexec/linuxutilities-vpn-directory"


def url(d):
    return f"http://{d['hub']}:8787"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("The VPN directory must not redirect")


def checked_inventory(d, inventory):
    if not isinstance(inventory, dict) or type(inventory.get("updated")) is not int:
        raise ValueError("Invalid VPN directory timestamp")
    if abs(time.time() - inventory["updated"]) > 100:
        raise ValueError("Expired inventory")
    rows = inventory.get("devices")
    if not isinstance(rows, list):
        raise ValueError("Invalid VPN directory")
    names, addresses, hubs = set(), set(), []
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("name"), str)
                or not re.fullmatch(NAME, row["name"]) or not isinstance(row.get("ip"), str)
                or row.get("role") not in ("peer", "hub") or type(row.get("seen")) is not int):
            raise ValueError("Invalid VPN device")
        ip = ipaddress.IPv4Address(row["ip"])
        name = row["name"].lower()
        if (not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified
                or name in names or ip in addresses):
            raise ValueError("Duplicate or invalid VPN identity")
        names.add(name)
        addresses.add(ip)
        if row["role"] == "hub":
            hubs.append(row["ip"])
    if hubs != [d["hub"]]:
        raise ValueError("Directory does not identify this hub")
    return rows


def devices(d):
    if d.get("local_hub"):
        from vpn_directory import SNAP
        if SNAP.stat().st_uid != 0:
            raise ValueError("Untrusted hub snapshot")
        return checked_inventory(d, json.loads(SNAP.read_text()))
    route(d)
    with build_opener(ProxyHandler({}), NoRedirect()).open(url(d) + "/devices.json", timeout=4) as r:
        inventory = json.loads(r.read(1024 * 1024))
    return checked_inventory(d, inventory)


def admin(d, *args):
    if d.get("local_hub"):
        subprocess.run(["sudo", ADMIN, *args], check=True)
        return
    hub = next((name for name, ip in d["nodes"].items() if ip == d["hub"]), None)
    if not hub:
        raise ValueError("Open Compute and link the hub SSH host first.")
    subprocess.run(
        [*ssh(d, hub), "-tt", hub, shlex.join(["sudo", ADMIN, *args])], check=True
    )


def enrollment_values(d, cfg):
    net = ipaddress.IPv4Network(cfg["network"])
    if net.prefixlen < 16 or ipaddress.IPv4Address(d["hub"]) not in net:
        raise ValueError("Invalid VPN network")
    pub = cfg["peer"]
    if not re.fullmatch(r"[A-Za-z0-9+/]{43}=", pub):
        raise ValueError("Invalid hub key")
    port = int(cfg["port"])
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    from wireguard_link import public_endpoint
    if cfg["vpn"]:
        public_endpoint(cfg["vpn"])
    lan = str(ipaddress.IPv4Address(cfg["lan"]))
    endpoints = [cfg["vpn"] or lan, lan]
    if len(base64.b64decode(pub, validate=True)) != 32:
        raise ValueError("Expected the WireGuard hub public key")
    return net, pub, port, endpoints


def enrollment_setup(win, data):
    from gi.repository import Gtk
    path = PROFILE.with_name("enrollment.json")
    dialog = Gtk.Dialog(title="Device enrollment settings", transient_for=win, modal=True)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Save settings", Gtk.ResponseType.OK)
    body = dialog.get_content_area()
    body.set_border_width(16)
    body.set_spacing(8)
    body.add(Gtk.Label(label="Use the trusted hub’s public settings. Never enter a private key."))
    entries = {}
    for key, label in (("network", "VPN network (CIDR)"), ("peer", "Hub public key"),
                       ("lan", "Home LAN IPv4"), ("vpn", "Public IPv4"), ("port", "UDP port")):
        body.add(Gtk.Label(label=label, xalign=0))
        entries[key] = Gtk.Entry()
        body.add(entries[key])
    entries["port"].set_text("51820")
    note = Gtk.Label(wrap=True)
    body.add(note)
    dialog.show_all()
    try:
        while dialog.run() == Gtk.ResponseType.OK:
            cfg = {k: w.get_text().strip() for k, w in entries.items()}
            cfg["interface"] = data["interface"]
            try:
                enrollment_values(data, cfg)
                cfg["port"] = int(cfg["port"])
                from network_setup import settings
                settings(cfg)
                save_settings(path, cfg)
                return True
            except (ValueError, OSError) as exc:
                note.set_text(str(exc))
        return False
    finally:
        dialog.destroy()


def enroll(d, name):
    import qrcode
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GdkPixbuf

    if not re.fullmatch(NAME, name):
        raise ValueError("Use letters, digits, dashes or underscores")
    cfg = json.loads(PROFILE.with_name("enrollment.json").read_text())
    net, pub, port, endpoints = enrollment_values(d, cfg)
    rows = devices(d)
    used = {r["ip"] for r in rows}
    if name.lower() in [r["name"].lower() for r in rows]:
        raise ValueError("Device name already taken")
    ip = next(str(a) for a in net.hosts() if str(a) not in used)
    private = subprocess.check_output(["wg", "genkey"])
    public = subprocess.check_output(["wg", "pubkey"], input=private).decode().strip()
    win = Gtk.Window(title="Private device enrollment")
    win.connect("destroy", lambda *_: Gtk.main_quit())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=18, spacing=8)
    win.add(box)
    import network_brand

    network_brand.apply(win)
    network_brand.header(box, "NETWORK   /   DEVICES")
    box.add(Gtk.Label(label=f"{name}   •   {ip}"))
    box.add(Gtk.Label(label="WireGuard on Android    +    Scan from QR code"))
    box.add(Gtk.Label(label="Private key included. Do not share or screenshot."))
    image = Gtk.Image()
    box.add(image)
    lan = Gtk.CheckButton(label="Home Wi-Fi endpoint (use one profile at a time)")
    if not cfg["vpn"]:
        lan.set_active(True)
        lan.set_sensitive(False)
    box.add(lan)

    def show(*_):
        endpoint = endpoints[int(lan.get_active())]
        payload = f"""[Interface]
PrivateKey = {private.decode().strip()}
Address = {ip}/32

[Peer]
PublicKey = {pub}
AllowedIPs = {d["hub"]}/32
Endpoint = {endpoint}:{port}
PersistentKeepalive = 25
"""
        qr = qrcode.QRCode(box_size=5, border=4)
        qr.add_data(payload)
        import io

        buf = io.BytesIO()
        qr.make_image().save(buf, format="PNG")
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(buf.getvalue())
        loader.close()
        image.set_from_pixbuf(loader.get_pixbuf())

    lan.connect("toggled", show)
    show()
    box.add(Gtk.Label(label="After connecting, open " + url(d)))
    done = Gtk.Button(label="Done · discard QR code")
    done.connect("clicked", lambda *_: win.destroy())
    box.add(done)
    print("Registering", name, ip, "on the hub. Enter the hub sudo password.")
    admin(d, "add", name, ip, public)
    win.show_all()
    Gtk.main()


def manage(d):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GLib

    win = Gtk.Window(title="LinuxUtilities • VPN devices")
    win.set_default_size(610, 480)
    win.connect("destroy", lambda *_: Gtk.main_quit())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=18, spacing=12)
    win.add(box)
    import network_brand

    network_brand.apply(win)
    network_brand.header(box, "NETWORK   /   DEVICES")
    header = Gtk.Label(label="Phone directory    " + url(d), selectable=True)
    box.add(header)
    scroll = Gtk.ScrolledWindow()
    box.pack_start(scroll, True, True, 0)
    grid = Gtk.Grid(row_spacing=10, column_spacing=16)
    scroll.add(grid)
    bar = Gtk.Box(spacing=8)
    box.add(bar)
    entry = Gtk.Entry(placeholder_text="New device name")
    bar.pack_start(entry, True, True, 0)
    note = Gtk.Label(
        label="Changes require hub sudo. Only the new device receives its key.",
        wrap=True,
    )
    box.add(note)

    def launch(*args):
        terminal(["/usr/bin/python3", str(Path(__file__).resolve()), *args])

    def add(*_):
        name = entry.get_text().strip()
        if not re.fullmatch(NAME, name):
            note.set_text(
                "Enter a device name with letters, digits, dashes or underscores."
            )
            return
        if not d.get("local_hub") and d["hub"] not in d["nodes"].values():
            note.set_text("Link the hub SSH host in Compute before adding a device.")
            return
        if not PROFILE.with_name("enrollment.json").exists() and not enrollment_setup(win, d):
            return
        launch("add", name)

    def remove(_, name, ip):
        dialog = Gtk.MessageDialog(
            transient_for=win,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=f"Revoke WireGuard access for {name} ({ip})?",
        )
        ok = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        if ok:
            launch("remove", name, ip)

    def refresh(*_):
        for w in grid.get_children():
            grid.remove(w)
        try:
            rows = devices(d)
            addresses = json.loads(
                subprocess.check_output(
                    ["ip", "-j", "-4", "addr", "show", "dev", d["interface"]]
                )
            )[0]["addr_info"]
            local = {item["local"] for item in addresses}
            for i, row in enumerate(rows):
                name, ip = row["name"], row["ip"]
                age = max(0, int(time.time()) - row["seen"])
                state = (
                    "Hub"
                    if row["role"] == "hub"
                    else (
                        "Never connected"
                        if not row["seen"]
                        else "Recent handshake"
                        if age < 181
                        else f"{age // 60} min ago"
                    )
                )
                for j, text in enumerate([name, ip, state]):
                    grid.attach(
                        Gtk.Label(label=text, xalign=0, selectable=True), j, i, 1, 1
                    )
                if row["role"] == "peer" and ip not in local:
                    b = Gtk.Button(label="Revoke")
                    b.connect("clicked", remove, name, ip)
                    grid.attach(b, 3, i, 1, 1)
            grid.show_all()
            note.set_text("SSH to the hub, then use a jump host for other devices.")
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            note.set_text("Directory unavailable. " + str(e))
        return True

    for text, callback in [("Add device · QR", add), ("Refresh", refresh)]:
        b = Gtk.Button(label=text)
        b.connect("clicked", callback)
        bar.add(b)
    win.show_all()
    GLib.idle_add(lambda: refresh() and False)
    GLib.timeout_add_seconds(30, refresh)
    Gtk.main()


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        try:
            data = profile()
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            if args:
                raise
            data = setup(exc)
            if not data:
                sys.exit(0)
        if not args:
            manage(data)
        elif len(args) == 2 and args[0] == "add":
            enroll(data, args[1])
        elif len(args) == 3 and args[0] == "remove" and re.fullmatch(NAME, args[1]):
            ipaddress.IPv4Address(args[2])
            admin(data, *args)
        else:
            raise ValueError("Expected add NAME or remove NAME IP")
    except Exception as e:
        print("Device setup stopped.", e)
        if sys.stdin.isatty():
            input("Press Enter to close.")
        sys.exit(1)
