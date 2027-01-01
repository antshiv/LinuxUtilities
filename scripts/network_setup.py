"""Pair a laptop through two public files. Private keys stay on the joining device."""

import ipaddress
import json
import os
import re
import socket
import subprocess as sp
import sys
import tempfile
from pathlib import Path

import wireguard_link as link
from compute_nodes import PROFILE, profile, terminal, validate_profile
from vpn_directory import NAME

KEY = PROFILE.with_name("pending.key")
FIELDS = ("interface", "hub", "peer", "lan", "vpn", "port")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        try:
            out.write(json.dumps(data, indent=2).encode())
            out.close()
            os.link(out.name, path)
        finally:
            os.unlink(out.name)


def read(path):
    with path.open("rb") as f:
        raw = f.read(32769)
    if len(raw) > 32768:
        raise ValueError("File too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise TypeError("Expected a network settings file")
    return data


def request(name):
    if not re.fullmatch(NAME, name):
        raise ValueError(
            "Use 1–32 letters, numbers, dashes or underscores. Start with a letter or number."
        )
    KEY.parent.mkdir(parents=True, exist_ok=True)
    if not KEY.exists():
        secret = sp.check_output(["wg", "genkey"])
        with open(
            os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as out:
            out.write(secret)
    pub = sp.check_output(["wg", "pubkey"], input=KEY.read_bytes()).decode().strip()
    return {"name": name, "public": pub}


def settings(cfg):
    result = {k: cfg[k] for k in FIELDS}
    result["mode"] = "auto"
    link.validate(result)
    if type(result["port"]) is not int:
        raise ValueError("Invalid UDP port")
    for k in ("lan", "vpn", "hub"):
        result[k] = str(ipaddress.IPv4Address(result[k]))
    return result


def invitation(data, cfg, req, rows):
    name, key = req["name"], req["public"]
    if not re.fullmatch(NAME, name) or not re.fullmatch(r"[A-Za-z0-9+/]{43}=", key):
        raise ValueError("Invalid laptop request")
    c = settings(cfg)
    net = ipaddress.IPv4Network(cfg["network"])
    if (
        c["hub"] != data["hub"]
        or net.prefixlen < 16
        or ipaddress.IPv4Address(c["hub"]) not in net
    ):
        raise ValueError("Check the enrollment network and hub")
    if any(r["name"].lower() == name.lower() for r in rows):
        raise ValueError("Device name already registered")
    used = {r["ip"] for r in rows} | {c["hub"]}
    addr = next((str(a) for a in net.hosts() if str(a) not in used), None)
    if not addr:
        raise ValueError("No free addresses")
    return dict(**c, name=name, public=key, address=addr)


def approve(src, dest):
    from vpn_devices import admin, devices

    data = profile()
    invite = invitation(
        data, read(PROFILE.with_name("enrollment.json")), read(src), devices(data)
    )
    print("Verify this name and public key with the laptop owner before approving.")
    print(invite["name"], invite["address"], invite["public"])
    if input("Type the device name to authorize it: ").strip() != invite["name"]:
        raise ValueError("Cancelled")
    if dest.exists():
        raise ValueError("Choose a new output filename")
    if data["hub"] not in data["nodes"].values():
        raise ValueError("Link the hub SSH alias before approving devices.")
    admin(data, "add", invite["name"], invite["address"], invite["public"])
    save(dest, invite)
    print("Return the approved settings to the laptop:", dest)


def check_invite(inv):
    c = settings(inv)
    if not KEY.exists() or request(inv["name"])["public"] != inv["public"]:
        raise ValueError("This approval belongs to another laptop")
    addr = ipaddress.IPv4Address(inv["address"])
    if (
        not addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_unspecified
        or str(addr) == c["hub"]
    ):
        raise ValueError("Invalid laptop address")
    p = validate_profile({"interface": c["interface"], "hub": c["hub"], "nodes": {}})
    return c, p, str(addr)


def join(src):
    inv = read(src)
    c, p, addr = check_invite(inv)
    dev = c["interface"]
    if PROFILE.exists() or link.HELPER.exists() or Path("/sys/class/net", dev).exists():
        raise ValueError(
            "Existing setup detected. Use the existing connection instead."
        )
    secret = KEY.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9+/]{43}=", secret):
        raise ValueError("Invalid local key")
    conf = f"""[Interface]
PrivateKey = {secret}
Address = {addr}/32

[Peer]
PublicKey = {c["peer"]}
AllowedIPs = {c["hub"]}/32
Endpoint = {c["lan"]}:{c["port"]}
PersistentKeepalive = 25
"""
    print("Verify the hub public key with the administrator:", c["peer"])
    print("Hub", c["hub"], "LAN", c["lan"], "VPN", c["vpn"], "port", c["port"])
    print("After joining, use Link SSH on trusted devices to enable remote metrics.")
    if (
        input(f"Enable {dev} at boot and install automatic switching? Type INSTALL: ")
        != "INSTALL"
    ):
        return

    def sudo(*args, **kw):
        sp.run(["sudo", *args], check=True, **kw)

    path = f"/etc/wireguard/{dev}.conf"
    unit = "wg-quick@" + dev
    sudo("-v")
    sudo(
        "sh",
        "-c",
        'umask 077; exec dd status=none conv=excl of="$1"',
        "create",
        path,
        input=conf.encode(),
    )
    try:
        sudo("systemctl", "enable", "--now", unit)
    except sp.CalledProcessError:
        sudo("systemctl", "disable", unit)
        sudo("rm", "--", path)
        raise
    save(PROFILE, p)
    KEY.unlink()
    with tempfile.NamedTemporaryFile(mode="w") as f:
        json.dump(c, f)
        f.flush()
        sudo(
            "/usr/bin/python3",
            "-I",
            str(Path(link.__file__).resolve()),
            "install",
            "--profile",
            f.name,
        )
    print("Installed. Open WireGuard to load the shared directory.")


def discover():
    def query(*args):
        return json.loads(sp.check_output(["ip", "-j", *args], timeout=3))

    result = []
    for dev in query("link", "show", "type", "wireguard"):
        for row in query("-4", "route", "show", "dev", dev["ifname"]):
            if row.get("dst", "default") == "default":
                continue
            net = ipaddress.IPv4Network(row["dst"])
            if net.prefixlen == 32 and net.is_private:
                result.append((dev["ifname"], str(net.network_address)))
    return result


def setup():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import network_brand
    from gi.repository import Gdk, Gtk

    win = Gtk.Window(title="WireGuard • Network setup")
    win.set_default_size(720, 440)
    win.connect("destroy", lambda *_: Gtk.main_quit())
    network_brand.apply(win)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #compute {background:#0b1320}
    #compute .node {background:#192737;border:1px solid #35495e;padding:14px}
    #compute .ready {color:#7de6ff;font-weight:bold}
    #compute button {background:#283e58}
    #compute button.primary {background:#65d9ed}
    #compute button:hover {background:#427dae;color:white}
    """)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
    )
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=20, spacing=12)
    win.add(root)
    configured = PROFILE.exists()
    network_brand.header(root, "ADD A DEVICE" if configured else "JOIN A NETWORK")
    note = Gtk.Label(xalign=0, wrap=True, max_width_chars=75)

    def section(title, body):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        col.get_style_context().add_class("node")
        root.add(col)
        head = Gtk.Label(label=title, xalign=0)
        head.get_style_context().add_class("ready")
        col.add(head)
        col.add(Gtk.Label(label=body, xalign=0, wrap=True, max_width_chars=78))
        row = Gtk.Box(spacing=8)
        col.add(row)
        return row

    def button(row, title, fn):
        b = Gtk.Button(label=title)
        b.get_style_context().add_class("primary")

        def click(*_):
            try:
                fn()
            except (ValueError, TypeError, KeyError, OSError, sp.SubprocessError) as e:
                note.set_text(str(e))

        b.connect("clicked", click)
        row.add(b)

    def choose(title, filename=None):
        action = Gtk.FileChooserAction.SAVE if filename else Gtk.FileChooserAction.OPEN
        dlg = Gtk.FileChooserNative.new(title, win, action, None, None)
        if filename:
            dlg.set_current_name(filename)
        return (
            Path(dlg.get_filename()) if dlg.run() == Gtk.ResponseType.ACCEPT else None
        )

    def launch(*args):
        terminal(["/usr/bin/python3", str(Path(__file__).resolve()), *map(str, args)])
        note.set_text("Follow the verification steps in the terminal.")

    if configured:
        row = section(
            "Linux laptop   /   Approve a request",
            "Ask the owner to open WireGuard on the new laptop and send their request file. Verify the public key, then return the approved settings privately.",
        )

        def pair():
            src = choose("Select laptop request")
            if src:
                dst = choose("Save approved settings", "approved-network.json")
                if dst:
                    launch("approve", src, dst)

        button(row, "Approve laptop…", pair)
        if not PROFILE.with_name("enrollment.json").exists():
            row.set_sensitive(False)
            note.set_text(
                "Approval requires the administrator’s enrollment.json and verified hub SSH access."
            )
        row = section(
            "Phone or tablet   /   Device directory",
            "Name a new mobile device and generate its private WireGuard QR code. You can also review or revoke existing peers.",
        )
        button(
            row,
            "Manage devices",
            lambda: sp.Popen(
                [sys.executable, str(Path(__file__).with_name("vpn_devices.py"))]
            ),
        )
    else:
        row = section(
            "1    Name this laptop",
            "Create a public request and send it to an administrator. Your private key stays here. On the administrator laptop choose Add device → Approve laptop.",
        )
        name = Gtk.Entry(text=socket.gethostname().split(".")[0], max_length=32)
        row.add(name)

        def send():
            req = request(name.get_text().strip())
            dest = choose("Save public request", req["name"] + "-request.json")
            if dest:
                save(dest, req)
                note.set_text(
                    "Confirm this public key with your administrator   " + req["public"]
                )
                note.set_selectable(True)

        button(row, "Save request…", send)
        row = section(
            "2    Load approved settings",
            "Choose the returned file. Review the hub key and routes in the terminal before enabling WireGuard and automatic LAN / VPN switching.",
        )

        def load():
            src = choose("Open approved settings")
            if src:
                check_invite(read(src))
                launch("join", src)

        button(row, "Install and connect…", load)
        row = section(
            "Already connected?   /   Use an existing tunnel",
            "Select your trusted WireGuard interface and hub address. The hub supplies the live device list. Use Link SSH afterwards to enable remote metrics.",
        )
        dev = Gtk.ComboBoxText.new_with_entry()
        try:
            for iface, addr in discover():
                dev.append_text(iface + " " + addr)
        except (OSError, ValueError, sp.SubprocessError):
            pass
        dev.set_active(0)
        dev.get_child().set_placeholder_text("wg0 10.20.0.1")
        row.add(dev)

        def use():
            iface, addr = dev.get_child().get_text().split()
            if (iface, addr) not in discover():
                raise ValueError("Select an active WireGuard route to the hub (/32).")
            p = validate_profile(
                {
                    "interface": iface,
                    "hub": addr,
                    "nodes": {},
                }
            )
            save(PROFILE, p)
            sp.Popen(
                [
                    sys.executable,
                    str(Path(__file__).with_name("compute_nodes.py")),
                    "network",
                ]
            )
            win.destroy()

        button(row, "Load directory", use)
    root.add(note)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == []:
            setup()
        elif sys.argv[1] == "approve":
            approve(*map(Path, sys.argv[2:]))
        elif sys.argv[1] == "join":
            join(Path(sys.argv[2]))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        EOFError,
        sp.SubprocessError,
    ) as exc:
        print("Setup stopped.", exc)
    if len(sys.argv) > 1 and sys.stdin.isatty():
        input("Press Enter to close.")
