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
    if KEY.is_symlink() or (KEY.exists() and (KEY.stat().st_uid != os.getuid() or KEY.stat().st_mode & 0o077)):
        raise ValueError("The pending device key must be a private local file.")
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
    if cfg.get("directory_probe") is True:
        result["directory_probe"] = True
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
    if not data.get("local_hub") and data["hub"] not in data["nodes"].values():
        raise ValueError("Link the hub SSH alias before approving devices.")
    admin(data, "add", invite["name"], invite["address"], invite["public"])
    save(dest, invite)
    print("Return the approved settings to the laptop:", dest)


def check_invite(inv):
    c = settings(inv)
    if not KEY.exists() or request(inv["name"])["public"] != inv["public"]:
        raise ValueError("This approval belongs to another laptop")
    addr = ipaddress.IPv4Address(inv["address"])
    hub = ipaddress.IPv4Address(c["hub"])
    if addr not in ipaddress.IPv4Network(f"{hub}/16", strict=False):
        raise ValueError("Approval address outside the hub network")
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
    if PROFILE.exists() or link.installed() or Path("/sys/class/net", dev).exists():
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
    print("This computer", inv["name"], "will use", addr, "and route only", c["hub"] + "/32")
    print("After joining, use Peer access to choose services on trusted devices.")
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
    sudo("mkdir", "-p", "-m", "700", "/etc/wireguard")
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
    save(PROFILE, p)
    KEY.unlink()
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


def create_hub(name, lan, vpn, network, port, count, *flags):
    import network_hub as hub
    cfg = hub.plan(name, lan, vpn, network, int(port), int(count))
    enrollment = PROFILE.with_name("enrollment.json")
    if PROFILE.exists() or enrollment.exists() or link.installed():
        raise ValueError("Existing VPN settings detected. No changes made.")
    print("Create a private hub on", lan, "with tunnel address", cfg["hub"])
    print("Reserve the LAN address and forward UDP", port, "on the router to", lan, "port", port)
    print("Devices are admitted one at a time. No router rules will be changed.")
    print("Allow existing SSH server over VPN:", "--ssh" in flags)
    if input("Type CREATE to install the hub: ").strip() != "CREATE":
        return
    tool = ["/usr/bin/python3", "-I", str(Path(hub.__file__).resolve())]
    sp.run(["sudo", *tool, name, lan, vpn, network, port, count, *flags], check=True)
    public = sp.check_output(["sudo", "wg", "show", hub.DEV, "public-key"], text=True).strip()
    cfg.update(peer=public, directory_probe=True)
    save(enrollment, cfg)
    save(PROFILE, dict(interface=hub.DEV, hub=cfg["hub"], nodes={}, local_hub=True))
    print("Hub public key:", public)
    print("Open Network → Approve computer for each new request. Verify both keys separately.")


def hub_dialog(Gtk, win, launch):
    import network_hub as hub
    addresses = hub.lan_addresses()
    if not addresses:
        raise ValueError("Connect the hub to its private LAN first.")
    dlg = Gtk.Dialog(title="Create a private network", transient_for=win, modal=True)
    dlg.set_name("compute")
    dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dlg.add_button("Review setup", Gtk.ResponseType.OK)
    body = dlg.get_content_area()
    body.set_border_width(18)
    body.set_spacing(8)
    body.add(Gtk.Label(label="Use the computer that stays on. Each additional computer must be approved.", wrap=True, xalign=0))
    grid = Gtk.Grid(column_spacing=18, row_spacing=10)
    body.add(grid)
    name = Gtk.Entry(text=socket.gethostname().split(".")[0][:32], width_chars=30)
    lan = Gtk.ComboBoxText()
    for addr in addresses:
        lan.append_text(addr)
    lan.set_active(0)
    vpn = Gtk.Entry(placeholder_text="Public IPv4 from router")
    net = Gtk.Entry(text=hub.suggest())
    port = Gtk.SpinButton.new_with_range(1024, 65535, 1)
    port.set_value(51820)
    count = Gtk.SpinButton.new_with_range(2, 254, 1)
    count.set_value(4)
    for i, (title, field) in enumerate([("Hub name", name), ("Computers including hub", count),
                                       ("Hub LAN address", lan), ("Router public IPv4", vpn),
                                       ("Private VPN subnet", net), ("WireGuard UDP port", port)]):
        grid.attach(Gtk.Label(label=title, xalign=0), 0, i, 1, 1)
        grid.attach(field, 1, i, 1, 1)
    ssh = Gtk.CheckButton(label="Allow an existing SSH server on TCP 22 for approved VPN peers")
    body.add(ssh)
    hint = Gtk.Label(xalign=0, wrap=True, max_width_chars=62)
    body.add(hint)
    def update(*_):
        hint.set_text(f"Router rule   •   UDP {port.get_value_as_int()} → {lan.get_active_text()}:{port.get_value_as_int()}\n"
                      f"Reserve this LAN address. Create {count.get_value_as_int()-1} requests on the other computers. "
                      "Keep SSH and application ports off the public router. No public IPv4? Ask your ISP about CGNAT.")
    for field in (count, port):
        field.connect("value-changed", update)
    lan.connect("changed", update)
    update()
    dlg.show_all()
    try:
        while dlg.run() == Gtk.ResponseType.OK:
            values = [name.get_text().strip(), lan.get_active_text(), vpn.get_text().strip(),
                      net.get_text().strip(), port.get_value_as_int(), count.get_value_as_int()]
            try:
                hub.plan(*values)
            except ValueError as exc:
                hint.set_text(str(exc))
                continue
            launch("create", *values, *(["--ssh"] if ssh.get_active() else []))
            break
    finally:
        dlg.destroy()


def setup():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import network_brand
    from gi.repository import Gdk, Gtk

    win = Gtk.Window(title="WireGuard • Network setup")
    win.set_default_size(780, 650)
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
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.add(root)
    win.add(scroll)
    configured = PROFILE.exists()
    network_brand.header(root, "ADD A DEVICE" if configured else "NETWORK SETUP")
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
        data = profile()
        if data.get("local_hub"):
            from vpn_devices import devices
            cfg = read(PROFILE.with_name("enrollment.json"))
            progress = Gtk.Label(xalign=0, selectable=True)
            root.add(progress)
            def refresh_hub():
                try:
                    total = len(devices(data))
                    progress.set_text(f"{total} of {cfg['count']} planned devices   •   UDP {cfg['port']} → {cfg['lan']}:{cfg['port']}\nHub key   {cfg['peer']}")
                except (OSError, ValueError, KeyError) as exc:
                    progress.set_text(str(exc))
                return True
            from gi.repository import GLib
            refresh_hub()
            GLib.timeout_add_seconds(5, refresh_hub)
        row = section(
            "Add a computer   /   Approve a request",
            "Ask the owner to open WireGuard on the new laptop and send their request file. Verify the public key, then return the approved settings privately.",
        )

        def pair():
            src = choose("Select laptop request")
            if src:
                dst = choose("Save approved settings", "approved-network.json")
                if dst:
                    launch("approve", src, dst)

        button(row, "Approve computer…", pair)
        if not PROFILE.with_name("enrollment.json").exists():
            row.get_children()[0].set_sensitive(False)
            def configure_admin():
                from vpn_devices import enrollment_setup
                if data["hub"] not in data["nodes"].values():
                    raise ValueError("On the hub use Approve computer. For remote administration, link the hub SSH alias first.")
                if enrollment_setup(win, data):
                    row_approval.get_children()[0].set_sensitive(True)
                    note.set_text("Hub settings saved. Verify each request with its owner.")
            row_approval = row
            button(row, "Configure remote approval…", configure_admin)
            note.set_text("Approve on the hub, or configure a trusted administration computer.")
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
        row = section("New network   /   Start here on the hub",
                      "Create a dedicated WireGuard network on an always-on Linux computer. For an existing hub, skip to Join.")
        button(row, "Create network…", lambda: hub_dialog(Gtk, win, launch))
        row = section(
            "Join   /   1    Name this computer",
            "Your private key stays here. Send the public request to the hub, then choose Approve computer there.",
        )
        name = Gtk.Entry(text=socket.gethostname().split(".")[0][:32], max_length=32, width_chars=32)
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
            "Scan this computer’s WireGuard routes. Choose a trusted LinuxUtilities hub to load devices.",
        )
        dev = Gtk.ComboBoxText.new_with_entry()
        def rescan():
            dev.remove_all()
            routes = discover()
            for iface, addr in routes:
                dev.append_text(iface + " " + addr)
            dev.set_active(0)
            note.set_text(f"Found {len(routes)} local WireGuard host routes. Choose your trusted hub." if routes else "No active WireGuard host routes. Join with a request above.")
        try:
            rescan()
        except (OSError, ValueError, sp.SubprocessError) as exc:
            note.set_text(str(exc))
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
            from vpn_devices import devices
            if not any(r["role"] == "hub" and r["ip"] == addr for r in devices(p)):
                raise ValueError("No matching LinuxUtilities directory at this address.")
            save(PROFILE, p)
            sp.Popen(
                [
                    sys.executable,
                    str(Path(__file__).with_name("compute_nodes.py")),
                    "network",
                ]
            )
            win.destroy()

        button(row, "Scan local VPNs", rescan)
        button(row, "Load directory", use)
    root.add(note)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == []:
            setup()
        elif sys.argv[1] == "create":
            create_hub(*sys.argv[2:])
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
