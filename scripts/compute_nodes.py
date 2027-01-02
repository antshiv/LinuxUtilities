#!/usr/bin/python3
"""WireGuard status, pinned SSH compute nodes and loopback-only forwarding."""

import argparse
import concurrent.futures
import ipaddress
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
from pathlib import Path

from wireguard_link import installed, HELPER, MODES, STATE, reachable, previous_state

PROFILE = (
    Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "linuxutilities/compute.json"
)
METRICS = """set -e
hostname
nproc
awk '/^MemTotal:/{t=$2}/^MemAvailable:/{a=$2}END{printf "%.1f / %.1f GiB available\\n",a/1048576,t/1048576}' /proc/meminfo
if command -v nvidia-smi >/dev/null; then
 timeout 4 nvidia-smi --query-gpu=name,memory.free --format=csv,noheader 2>/dev/null || true
fi"""
OPTIONS = [
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "ForwardAgent=no",
    "-o",
    "ForwardX11=no",
    "-o",
    "ConnectTimeout=7",
    "-o",
    "ServerAliveInterval=20",
    "-o",
    "ServerAliveCountMax=2",
]


def validate_profile(data):
    if not isinstance(data, dict) or not isinstance(data.get("interface"), str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", data["interface"]
    ):
        raise ValueError("Invalid WireGuard interface")
    if not isinstance(data.get("nodes"), dict):
        raise ValueError("Missing SSH node list")
    for alias in data["nodes"]:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", alias):
            raise ValueError("Invalid SSH alias")
    for address in [data.get("hub"), *data["nodes"].values()]:
        if not isinstance(address, str):
            raise ValueError("Expected a tunnel IPv4 address")
        ip = ipaddress.IPv4Address(address)
        if ip.is_loopback or ip.is_unspecified or ip.is_multicast:
            raise ValueError("Expected a tunnel IPv4 address")
    return data


def save_profile(data, *, replace=False):
    save_settings(PROFILE, validate_profile(data), replace=replace)


def save_settings(path, data, *, replace=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, indent=2)
            f.flush()
            if replace:
                tmp.replace(path)
            else:
                os.link(tmp, path)  # Never overwrite a concurrent first-run setup.
        finally:
            tmp.unlink(missing_ok=True)


def interfaces():
    rows = json.loads(sp.check_output(
        ["ip", "-j", "link", "show", "type", "wireguard"], timeout=3
    ))
    return [r["ifname"] for r in rows if "UP" in r.get("flags", [])]


def single_hub(interface):
    routes = json.loads(sp.check_output(
        ["ip", "-j", "-4", "route", "show", "dev", interface], timeout=3
    ))
    if len(routes) == 1 and not routes[0].get("gateway"):
        net = ipaddress.IPv4Network(routes[0]["dst"])
        if net.prefixlen == 32 and net.network_address.is_private:
            return str(net.network_address)
    return ""


def discover():
    # Only bootstrap automatically from our installed WireGuard helper.
    # A generic VPN or a default route does not identify a management hub.
    if not STATE.exists() or STATE.stat().st_uid != 0:
        return None
    state = json.loads(STATE.read_text())
    interface = state.get("interface") if isinstance(state, dict) else None
    checked = state.get("checked") if isinstance(state, dict) else None
    if not isinstance(checked, (int, float)) or not 0 <= time.time() - checked <= 110:
        return None
    if not interface or interface not in interfaces():
        return None
    hub = single_hub(interface)
    if not hub:
        return None
    data = validate_profile(dict(interface=interface, hub=hub, nodes={}))
    route(data)
    return data


def profile():
    if not PROFILE.exists():
        data = discover()
        if not data:
            raise ValueError("No dedicated WireGuard hub detected. Open Compute to connect.")
        try:
            save_profile(data)
        except FileExistsError:
            pass
    return validate_profile(json.loads(PROFILE.read_text()))


def local_info():
    return f"{os.uname().nodename}   ·   {os.cpu_count()} CPU threads   ·   {os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') / 2**30:.1f} GiB RAM"


def setup(reason):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    import network_brand

    dialog = Gtk.Dialog(title="LinuxUtilities • Compute")
    network_brand.apply(dialog)
    dialog.set_default_size(640, 360)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    dialog.add_button("Detect again", Gtk.ResponseType.APPLY)
    repair = PROFILE.exists()
    connect = dialog.add_button("Back up and repair" if repair else "Connect hub", Gtk.ResponseType.OK)
    body = dialog.get_content_area()
    body.set_spacing(12)
    body.set_border_width(20)
    network_brand.header(body, "COMPUTE")
    body.add(Gtk.Label(label="This computer   ·   " + local_info(), xalign=0))
    body.add(Gtk.Label(label="Remote nodes are optional. Connect WireGuard, then select Detect again.", xalign=0))
    interface = Gtk.ComboBoxText()
    hub = Gtk.Entry(placeholder_text="WireGuard hub IPv4 address")
    note = Gtk.Label(label=str(reason), xalign=0, wrap=True)
    def detect(*_):
        try:
            hub.set_text(single_hub(interface.get_active_text()) if interface.get_active_text() else "")
        except (ValueError, KeyError, OSError, sp.SubprocessError) as exc:
            note.set_text(str(exc))
    interface.connect("changed", detect)
    for widget in (interface, hub, note):
        body.add(widget)
    dialog.show_all()
    response = Gtk.ResponseType.APPLY
    while True:
        try:
            if response == Gtk.ResponseType.APPLY:
                interface.remove_all()
                for name in interfaces():
                    interface.append_text(name)
                interface.set_active(0)
                connect.set_sensitive(interface.get_active_text() is not None)
                if not interface.get_active_text():
                    note.set_text("No active WireGuard interfaces. Local tools are available offline.")
            else:
                data = validate_profile(dict(interface=interface.get_active_text(), hub=hub.get_text().strip(), nodes={}))
                route(data)
                if repair and PROFILE.exists():
                    # Repair only after explicit confirmation and preserve the original.
                    try:
                        return_data = validate_profile(json.loads(PROFILE.read_text()))
                    except ValueError:
                        pass
                    else:
                        dialog.destroy()
                        return return_data
                    backup = PROFILE.with_suffix(f".backup-{time.time_ns()}.json")
                    os.link(PROFILE, backup)
                    save_profile(data, replace=True)
                else:
                    save_profile(data)
                dialog.destroy()
                return data
        except (ValueError, KeyError, OSError, sp.SubprocessError) as exc:
            note.set_text(str(exc))
        response = dialog.run()
        if response not in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY):
            dialog.destroy()
            return None


def route(data):
    routes = json.loads(
        sp.check_output(["ip", "-j", "-4", "route", "get", data["hub"]], timeout=3)
    )
    if not routes or routes[0].get("dev") != data["interface"]:
        raise ValueError("WireGuard route unavailable")


def status(data, selected=None):
    try:
        route(data)
        if not STATE.exists():
            return f"{data['interface']}  ·  Route active  ·  Automatic switching not installed"
        state = json.loads(STATE.read_text())
        if (
            state["interface"] != data["interface"]
            or time.time() - state["checked"] > 110
        ):
            return "WireGuard route active  ·  Link check expired"
        if selected is not None:
            selected(state["mode"])
        return f"{data['interface']}   ·   {state['mode'].title()}   /   {state['link'].upper()}   ·   Hub {data['hub']}"
    except (OSError, ValueError, sp.SubprocessError, KeyError):
        return "WireGuard offline  ·  Choose Auto to reconnect"


def sync_command():
    script = Path(__file__).resolve().with_name("wireguard_link.py")
    return ["sudo", "/usr/bin/python3", "-I", str(script), "upgrade"]


def hub_status(data):
    state = previous_state(data)
    hub = data["hub"]
    if state.get("mode") == "off":
        return False, "WireGuard disconnected · Select Auto to resume"
    try:
        route(data)
    except (OSError, ValueError, sp.SubprocessError, KeyError, IndexError):
        return False, f"No route to {hub} through {data['interface']} · Checking again in 10s"
    age = time.time() - state.get("checked", 0)
    stamp = state.get("handshake")
    if not 0 <= age <= 60 or stamp is None:
        detail = "Handshake data unavailable"
    elif not stamp:
        detail = "No handshake yet"
    else:
        elapsed = max(0, int(time.time()) - stamp)
        detail = f"Handshake {elapsed}s ago" if elapsed <= 180 else f"Stale handshake · {elapsed}s ago"
    if reachable(data):
        return True, f"Hub {hub} · SSH reachable · {detail}"
    if state.get("directory_probe") and reachable(data, 8787):
        return False, f"VPN directory online · {detail} · SSH is optional"
    if stamp is None and state.get("checked") and state.get("link") == "offline":
        detail += " · Run linuxutilities wireguard sync to update recovery"
    return False, f"Hub {hub}:22 unreachable · {detail} · SSH probes paused · Retrying in 10s"


def ssh(data, name, batch=True):
    if name not in data["nodes"]:
        raise ValueError("Unknown compute node")
    route(data)
    opts = ["ssh", *OPTIONS]
    if batch:
        opts += ["-o", "BatchMode=yes"]
    config = dict(
        line.split(" ", 1)
        for line in sp.check_output(
            [*opts, "-G", name],
            text=True,
            stdin=sp.DEVNULL,
            stderr=sp.DEVNULL,
            timeout=4,
        ).splitlines()
        if " " in line
    )
    if config.get("hostname") != data["nodes"][name]:
        raise ValueError("SSH destination differs from profile")
    jump = config.get("proxyjump")
    if jump and (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", jump)
        or data["nodes"].get(jump) != data["hub"]
    ):
        raise ValueError("Unknown SSH jump host")
    if jump:
        # Force the jump to the pinned hub and use the same batch policy.
        opts += [
            "-o",
            f"ProxyCommand=ssh -o BatchMode={'yes' if batch else 'no'} -o StrictHostKeyChecking=yes -o ForwardAgent=no -o ConnectTimeout=7 -o HostName={data['hub']} -W %h:%p {jump}",
        ]
    elif data["nodes"][name] != data["hub"]:
        direct = dict(data, hub=data["nodes"][name])
        route(direct)
    return opts


def inspect(data, name):
    try:
        proc = sp.run(
            [*ssh(data, name), "-T", "-o", "ClearAllForwardings=yes", name, METRICS],
            check=False,
            stdin=sp.DEVNULL,
            text=True,
            capture_output=True,
            timeout=15,
        )
        lines = proc.stdout.strip().splitlines()
        if proc.returncode or len(lines) < 3:
            return False, (proc.stderr.strip().splitlines() or ["SSH check failed"])[
                -1
            ][:140]
        return (
            True,
            f"{lines[0]}   ·   {int(lines[1])} CPU threads   ·   {lines[2]}"
            + ("   ·   " + ", ".join(lines[3:]) if lines[3:] else ""),
        )
    except (ValueError, OSError, sp.SubprocessError) as exc:
        return False, str(exc)


def forward(data, name, local, remote):
    if not (1024 <= local <= 65535 and 1 <= remote <= 65535):
        raise ValueError("Invalid port")
    return [
        *ssh(data, name),
        "-N",
        "-T",
        "-o",
        "ExitOnForwardFailure=yes",
        "-L",
        f"127.0.0.1:{local}:127.0.0.1:{remote}",
        name,
    ]


def terminal(argv):
    from desktop_runtime import terminal_command
    return sp.Popen(terminal_command(argv))


def gui(data, network=False, engines=False, parent=None):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    from vpn_devices import devices
    from compute_dashboard import Dashboard

    win = parent or Gtk.Window(title="Antshiv Network • LinuxUtilities")
    if parent is None:
        win.set_default_size(1140, 690)
    import network_brand

    if parent is None:
        network_brand.apply(win)
        win.set_name("mesh")
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #mesh {background:#0b1320;color:#f4f9ff}
    #mesh label, #mesh entry {font:14px "Noto Sans", sans-serif}
    #mesh list#capabilities {background:#0f1c2a;color:#ecf6ff}
    #mesh list#capabilities row {border-bottom:1px solid #263a4e;padding:3px 8px}
    #mesh list#capabilities row:hover {background:#1b3045}
    #mesh list#capabilities row:selected {background:#204056}
    #mesh entry {background:#182b40;color:#eef6ff}
    #mesh .title {font: bold 24px Oswald, sans-serif}
    #mesh .meta {color:#bacbdf;font-size:13px}
    #mesh .ready {color:#f4fbff;font-weight:bold}
    #mesh .err {color:#ffa992;font-size:13px}
    #mesh .node {background:#192737;border:1px solid #35495e;border-radius:8px;padding:5px 12px}
    #mesh .quick {background:linear-gradient(110deg,#103b47,#24284d);border:1px solid #5799cb;border-radius:10px;padding:13px 16px;box-shadow:0 0 9px rgba(65,192,253,0.16)}
    #mesh .accent {color:#7de6ff;font-weight:bold;font-size:12px;letter-spacing:1px}
    #mesh .badge {background:#253c53;color:#9cdfff;border-radius:12px;padding:2px 9px;font-size:12px}
    #mesh .active {background:#12423e;color:#80eed1}
    #mesh button, #mesh spinbutton, #mesh entry {background:#233448;color:#ecf6ff;border:1px solid #42576e;border-radius:6px;box-shadow:none;text-shadow:none;min-height:24px;padding:2px 11px}
    #mesh stackswitcher button:checked {background:#65d9ed;color:#112a27}
    #mesh button label {font-size:13px}
    #mesh button:hover {background:#304962;border-color:#6ccfe4}
    #mesh button.primary {background:#65d9ed;color:#092638;border-color:#81edff;box-shadow:0 0 8px rgba(72,210,243,0.25)}
    #mesh button.primary label {font-weight:bold}
    #mesh button.connect {background:linear-gradient(100deg,#088da9,#5355cc);color:white;border-color:#79c8ff;padding:6px 24px}
    #mesh button.primary:hover {background:#94edff;color:#0b2438}
    #mesh list#capabilities button:disabled {opacity:0.45}
    #mesh button:active {background:#309cb6}
    #mesh button:focus {outline:2px solid #a3eaff;outline-offset:1px}
    #mesh spinbutton button {padding:0 4px;border:0}
    """)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
    )

    def box(parent, vertical=False, expand=False):
        w = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL
            if vertical
            else Gtk.Orientation.HORIZONTAL,
            spacing=10,
        )
        parent.pack_start(w, expand, expand, 0)
        return w

    def label(parent, text, style="meta", expand=False):
        w = Gtk.Label(label=text, xalign=0)
        w.set_line_wrap(True)
        w.set_selectable(style not in ("title", "ready"))
        w.get_style_context().add_class(style)
        parent.pack_start(w, expand, expand, 0)
        return w

    def button(parent, text, func, primary=False):
        b = Gtk.Button(label=text)
        b.set_valign(Gtk.Align.CENTER)
        if primary:
            b.get_style_context().add_class("primary")

        def click(*_):
            try:
                func()
            except (ValueError, OSError, sp.SubprocessError) as exc:
                note.set_text(str(exc))

        b.connect("clicked", click)
        parent.pack_start(b, False, False, 0)
        return b

    shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=18)
    if parent is None:
        win.add(shell)
    else:
        shell.set_name("mesh")
    header = network_brand.header(shell, "COMPUTE")
    stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
    shell.pack_start(stack, True, True, 0)
    shell.pages = stack
    button(header, "Setup", lambda: sp.Popen([sys.executable, str(Path(__file__).with_name("infrastructure.py"))]))
    def add_manager():
        from engine_manager import panel
        manager = panel(Gtk, GLib, win, terminal, data, add_ssh if data else None,
                        lambda: sp.Popen([sys.executable, str(Path(__file__).with_name("network_setup.py"))]))
        stack.add_titled(manager, "engines", "AI Engines")
        if data:
            manager.connect("map", lambda *_: threading.Thread(target=fetch_directory, daemon=True).start())
        chooser = Gtk.StackSwitcher(stack=stack)
        header.pack_start(chooser, False, False, 0)
        stack.show_all()
        stack.set_visible_child_name("engines" if engines else "network" if network and data else "compute")

    if data is None:
        dashboard = Dashboard({"nodes": {}}, ssh, None, None)
        stack.add_titled(dashboard.root, "compute", "Dashboard")
        add_manager()

        def connect_hub():
            connected = setup("Connect a trusted hub to view other devices.")
            if connected and parent is not None:
                note.set_text("Connected. Reopen AI Lab to load the network.")
            elif connected:
                os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), "gui"])

        button(header, "Join network", lambda: sp.Popen([sys.executable, str(Path(__file__).with_name("network_setup.py"))]))
        button(header, "Connect network", connect_hub)
        button(header, "Refresh", lambda: stack.get_visible_child().refresh_models() if stack.get_visible_child_name()=="engines" else dashboard.poll(True))
        note = label(shell, "Local mode   ·   Remote compute is optional")
        if parent is not None:
            shell.show_all()
            dashboard.poll(True)
            return shell
        win.connect("destroy", lambda *_: Gtk.main_quit())
        win.show_all()
        dashboard.poll(True)
        Gtk.main()
        return

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    stack.add_titled(root, "network", "Network")
    title = box(root)
    import peer_panel
    label(title, "WireGuard devices", "title", True)
    button(title, "Saved access", lambda: peer_panel.show(win, data))
    button(
        title,
        "+  Add device",
        lambda: sp.Popen(
            ["/usr/bin/python3", str(Path(__file__).with_name("network_setup.py"))]
        ),
        True,
    )
    button(
        title,
        "Install on Android",
        lambda: sp.Popen(
            ["/usr/bin/python3", str(Path(__file__).with_name("network_install_qr.py"))]
        ),
    )
    button(header, "Refresh", lambda: refresh())
    quick = box(root)
    quick.get_style_context().add_class("quick")
    info = box(quick, True, True)
    info.set_spacing(3)
    label(info, "QUICK START    /    WIREGUARD", "accent")
    label(info, "Connect to your private network", "ready")
    label(info, "LAN only · No public endpoint" if data.get("lan_only") else "Auto switches between your home LAN and public VPN endpoint.")
    actions = box(quick, True, True)
    actions.set_spacing(4)
    connect = button(actions, "⚡   Connect automatically", lambda: mode("auto"), True)
    connect.get_style_context().add_class("connect")
    steps = label(actions, "Checking connection…")
    button(
        quick, "Copy CLI command", lambda: copy_text("linuxutilities wireguard auto")
    )
    panel = box(root)
    panel.get_style_context().add_class("node")
    policy = box(panel, True, True)
    policy.set_spacing(5)
    link = label(policy, status(data), "ready")
    modes = box(policy)
    modes.set_spacing(6)
    label(modes, "Route policy")
    panel.pack_start(
        Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 4
    )
    summary = box(panel, True)
    summary.set_spacing(4)
    count = label(summary, "Checking devices…", "ready")
    label(summary, "Hub   " + data["hub"])
    traffic = label(summary, "")
    from gi.repository import GdkPixbuf

    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(b"""<svg xmlns="http://www.w3.org/2000/svg" width="106" height="68">
      <g stroke="#78bce4" stroke-width="1.5" fill="none">
      <path d="M8 34L30 8H76L98 34L76 60H30Z M8 34H98 M30 8L76 60M76 8L30 60"/>
      <g fill="#555ec2"><circle cx="8" cy="34" r="5"/><circle cx="30" cy="8" r="5"/><circle cx="30" cy="60" r="5"/></g>
      <g fill="#178679" stroke="#79e7cc"><circle cx="76" cy="8" r="5"/><circle cx="98" cy="34" r="5"/><circle cx="76" cy="60" r="5"/></g>
      <circle cx="53" cy="34" r="8" fill="#265e81"/></g></svg>""")
    loader.close()
    panel.add(Gtk.Image.new_from_pixbuf(loader.get_pixbuf()))

    def mode(value):
        if not installed():
            note.set_text(
                "Install the WireGuard helper first. See the Control Center guide."
            )
            return
        if value == "off":
            dialog = Gtk.MessageDialog(
                transient_for=win,
                modal=True,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.OK_CANCEL,
                text="Disconnect WireGuard and stop automatic connections?",
            )
            ok = dialog.run() == Gtk.ResponseType.OK
            dialog.destroy()
            if not ok:
                return
        terminal(["sudo", str(HELPER), value])
        note.set_text("Authenticate in the terminal. Refresh to check the new route.")

    route_buttons = {}
    for value, title in zip(MODES, ("Auto", "Home LAN", "Public VPN", "Disconnect")):
        if value != "vpn" or not data.get("lan_only"):
            route_buttons[value] = button(modes, title, lambda v=value: mode(v))

    def reconnect():
        terminal(
            [
                "sudo",
                "systemctl",
                "restart",
                "wg-quick@" + data["interface"] + ".service",
            ]
        )
        note.set_text(
            "Restarting the tunnel after authentication. Refresh in a few seconds."
        )

    button(modes, "Reconnect", reconnect)

    def sync_helper():
        terminal(sync_command())
        note.set_text("Authenticate to update automatic recovery with your existing keys and route.")

    button(modes, "Sync helper", sync_helper)

    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    root.pack_start(scroll, True, True, 0)
    cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    scroll.add(cards)
    labels = {}
    state_labels = {}
    by_ip = {ip: name for name, ip in data["nodes"].items()}
    directory_note = label(root, "Checking the VPN directory…")
    layout = None
    metrics = {}

    def copy_text(ip):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(ip, -1)
        note.set_text("Copied " + ip)

    def display_metrics(name, result):
        if name not in labels:
            return
        ok, txt = result
        w = labels[name]
        w.set_text(txt)
        w.get_style_context().remove_class("meta" if not ok else "err")
        w.get_style_context().add_class("meta" if ok else "err")

    def populate(rows, local):
        nonlocal layout
        rows = sorted(rows, key=lambda r: int(ipaddress.IPv4Address(r["ip"])))
        identity = [(r["name"], r["ip"], r["ip"] in local) for r in rows]
        recent = sum(
            1
            for r in rows
            if r.get("seen")
            and 0 <= time.time() - r["seen"] <= 180
            and r.get("role") == "peer"
        )
        count.set_text(
            f"{len(rows)} devices   ·   {recent} recent peers"
            if local
            else f"{len(rows)} configured"
        )
        if identity != layout:
            layout = identity
            for child in cards.get_children():
                child.destroy()
            labels.clear()
            state_labels.clear()
            for name, addr, self_node in identity:
                alias = by_ip.get(addr)
                card = box(cards)
                card.get_style_context().add_class("node")
                col = box(card, True, True)
                col.set_spacing(1)
                heading = box(col)
                label(heading, name + "   ·   " + addr, "ready")
                state_labels[addr] = label(heading, "", "badge")
                if alias and not self_node:
                    labels[alias] = label(col, "Checking SSH…")
                    if alias in metrics:
                        display_metrics(alias, metrics[alias])
                if local and not self_node and addr != data["hub"]:
                    label(col, "Via hub   ·   Choose services to allow on this computer")
                    button(card, "Peer access", lambda n=name, ip=addr: peer_panel.show(win, data, (n, ip)), True)
                button(card, "Copy IP", lambda ip=addr: copy_text(ip))
                if not alias and not self_node:
                    button(card, "Link SSH", lambda ip=addr: add_ssh(ip))
                if alias and not self_node:
                    button(
                        card,
                        "SSH terminal",
                        lambda n=alias: terminal([*ssh(data, n, False), n]),
                    )
            cards.show_all()
        for r in rows:
            addr = r["ip"]
            seen = r.get("seen")
            if addr in local:
                txt = "This laptop"
            elif seen is None:
                txt = "Configured"
            elif r["role"] == "hub":
                txt = "VPN hub"
            elif not seen:
                txt = "Never connected"
            else:
                age = max(0, int(time.time()) - seen)
                txt = (
                    f"Handshake {age}s ago"
                    if age <= 180
                    else f"Last handshake {age // 60} min ago"
                )
            badge = state_labels[addr]
            badge.set_text("●  " + txt)
            ctx = badge.get_style_context()
            if addr in local or (seen and 0 <= time.time() - seen <= 180):
                ctx.add_class("active")
            else:
                ctx.remove_class("active")

    configured = [{"name": n, "ip": a} for n, a in data["nodes"].items()]
    populate(configured, set())
    fetching = False
    checking = False
    last_scan = 0.0

    def directory_ready(rows, local):
        nonlocal fetching
        fetching = False
        dashboard.inventory(rows or [], local)
        stack.get_child_by_name("engines").update_directory(rows or [], local)
        dashboard.hub_status(dashboard.remote_ready, dashboard.health.get_text())
        if rows is None:
            directory_note.set_text(
                "Directory unavailable  •  Activity is unverified. Showing configured nodes."
            )
            populate(configured, set())
        else:
            populate(rows, local)
            directory_note.set_text(
                f"{len(rows)} devices   •   Handshakes show VPN activity. SSH checks run separately."
            )

        if not dashboard.remote_ready:
            directory_note.set_text(dashboard.health.get_text())
            for name in labels:
                display_metrics(name, (False, "Paused · Waiting for hub SSH"))

    def fetch_directory():
        try:
            rows = devices(data)
            ips = json.loads(
                sp.check_output(
                    ["ip", "-4", "-j", "addr", "show", "dev", data["interface"]],
                    timeout=3,
                )
            )[0]
            local = {a["local"] for a in ips["addr_info"]}
            for r in rows:
                ipaddress.IPv4Address(r["ip"])
                if (
                    not isinstance(r["name"], str)
                    or not isinstance(r["seen"], int)
                    or r["role"] not in ("hub", "peer")
                ):
                    raise ValueError("Invalid device row")
            GLib.idle_add(directory_ready, rows, local)
        except (
            ValueError,
            OSError,
            sp.SubprocessError,
            KeyError,
            TypeError,
            IndexError,
        ):
            GLib.idle_add(directory_ready, None, set())

    tunnels = box(root, True)
    tunnels.set_spacing(6)
    tunnels.get_style_context().add_class("node")
    label(
        tunnels,
        "Private AI service tunnels   /   Remote loopback port forwarding",
        "ready",
    )
    row = box(tunnels)
    label(row, "Remote node")
    picker = Gtk.ComboBoxText()
    for alias in data["nodes"]:
        picker.append_text(alias)
    if data["nodes"]:
        picker.set_active(0)
    row.add(picker)

    def port(text, value, low):
        label(row, text)
        w = Gtk.SpinButton.new_with_range(low, 65535, 1)
        w.set_value(value)
        row.add(w)
        return w

    remote = port("Remote", 11434, 1)
    local = port("Local", 11435, 1024)
    tunnel = None

    def stop():
        nonlocal tunnel
        if tunnel:
            if tunnel.poll() is None:
                tunnel.terminate()
                try:
                    tunnel.wait(timeout=2)
                except sp.TimeoutExpired:
                    tunnel.kill()
                    tunnel.wait()
            tunnel = None
        toggle.set_label("Open tunnel")
        for w in (picker, local, remote):
            w.set_sensitive(True)

    def open_port():
        nonlocal tunnel
        if tunnel:
            stop()
            note.set_text("Tunnel closed.")
            return
        name = picker.get_active_text()
        cmd = forward(data, name, local.get_value_as_int(), remote.get_value_as_int())
        tunnel = sp.Popen(cmd, stdin=sp.DEVNULL, stderr=sp.PIPE, text=True)
        toggle.set_label("Close tunnel")
        for w in (picker, local, remote):
            w.set_sensitive(False)
        note.set_text(
            f"SSH forwarding requested   ·   127.0.0.1:{local.get_value_as_int()} → {name}:{remote.get_value_as_int()}"
        )

    toggle = button(row, "Open tunnel", open_port, True)
    note = label(
        tunnels,
        "Start a service on the node first. Closing this window stops the tunnel.",
    )

    def add_ssh(ip=None):
        nonlocal layout, by_ip, configured
        dialog = Gtk.Dialog(title="Link an existing SSH host", transient_for=win, modal=True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Link host", Gtk.ResponseType.OK)
        body = dialog.get_content_area()
        body.set_border_width(18)
        body.set_spacing(10)
        alias = Gtk.Entry(placeholder_text="SSH alias or tunnel IPv4 address")
        address = Gtk.Entry(text=ip or data["hub"], placeholder_text="Pinned tunnel IPv4 address")
        body.add(Gtk.Label(label="Link a verified SSH host for periodic read-only metrics."))
        body.add(Gtk.Label(label="The dashboard runs a Python 3 probe over SSH for RAM, GPU, models and jobs.", wrap=True))
        body.add(alias)
        body.add(address)
        if ip:
            alias.set_text(ip)
        error = Gtk.Label(xalign=0, wrap=True)
        body.add(error)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            name = alias.get_text().strip()
            addr = address.get_text().strip()
            try:
                if name in data["nodes"] or addr in by_ip:
                    raise ValueError("This name or address is already linked.")
                updated = validate_profile(dict(data, nodes={**data["nodes"], name: addr}))
                ssh(updated, name)  # Resolve and verify the route before saving.
                if profile() != data:
                    raise ValueError("Settings changed. Reopen Compute before linking.")
                save_profile(updated, replace=True)
            except (ValueError, OSError, sp.SubprocessError) as exc:
                error.set_text(str(exc))
                continue
            data.update(updated)
            by_ip[addr] = name
            configured.append(dict(name=name, ip=addr))
            picker.append_text(name)
            if not tunnel:
                picker.set_active(len(data["nodes"])-1)
            toggle.set_sensitive(True)
            layout = None
            populate(configured, set())
            refresh()
            break
        dialog.destroy()

    button(modes, "Link SSH host", add_ssh)
    toggle.set_sensitive(bool(data["nodes"]))
    if not data["nodes"]:
        note.set_text("Link an SSH host to enable terminal access and private tunnels.")

    def poll():
        if tunnel and tunnel.poll() is not None:
            errors = tunnel.stderr.read().splitlines()
            stop()
            note.set_text(errors[-1][:150] if errors else "Tunnel closed.")
        return True

    def open_terminal(name):
        try:
            terminal([*ssh(data, name, False), name])
        except (ValueError, OSError, sp.SubprocessError) as exc:
            dialog = Gtk.MessageDialog(transient_for=win, buttons=Gtk.ButtonsType.CLOSE, text=str(exc))
            dialog.run()
            dialog.destroy()

    dashboard = Dashboard(data, ssh, add_ssh, open_terminal)
    stack.add_titled(dashboard.root, "compute", "Dashboard")
    stack.child_set_property(dashboard.root, "position", 0)
    add_manager()
    busy = set()

    def done(name, result):
        busy.discard(name)
        metrics[name] = result
        if dashboard.remote_ready:
            display_metrics(name, result)

    def check(name):
        GLib.idle_add(done, name, inspect(data, name))

    def refresh(force=True):
        nonlocal checking
        if parent is not None and not force and not shell.get_mapped():
            return True
        if stack.get_visible_child_name()=="engines":
            if force: stack.get_visible_child().refresh_models()
            return True
        if not checking:
            checking = True
            def probe():
                GLib.idle_add(after_probe, force, *hub_status(data))
            threading.Thread(target=probe, daemon=True).start()
        return True

    def after_probe(force, ready, message):
        nonlocal checking, fetching, last_scan
        checking = False
        if dashboard.closed:
            return False
        recovered = ready and not dashboard.remote_ready
        dashboard.hub_status(ready, message)
        for control in route_buttons.values():
            control.get_style_context().remove_class("primary")

        def highlight(value):
            if value in route_buttons and value != "off":
                route_buttons[value].get_style_context().add_class("primary")

        link.set_text("Interface   " + status(data, highlight))
        iface = Path("/sys/class/net") / data["interface"]
        steps.set_text(
            "1  WireGuard "
            + ("✓" if shutil.which("wg") else "missing")
            + "    2  "
            + data["interface"]
            + (" ✓" if iface.exists() else " inactive")
            + "    3  Auto "
            + ("✓" if installed() else "unavailable")
        )
        try:
            rx, tx = [
                int((iface / "statistics" / (field + "_bytes")).read_text()) / 1048576
                for field in ("rx", "tx")
            ]
            traffic.set_text(f"↑ {tx:.1f} MiB   ↓ {rx:.1f} MiB")
        except (OSError, ValueError):
            traffic.set_text("No traffic data")
        scan = force or recovered or time.monotonic() - last_scan >= 30
        if scan and not fetching:
            last_scan = time.monotonic()
            fetching = True
            threading.Thread(target=fetch_directory, daemon=True).start()
        directory_note.set_text(message)
        if not ready:
            metrics.clear()
            for name in labels:
                display_metrics(name, (False, "Paused · Waiting for hub SSH"))
        if stack.get_visible_child_name() == "compute":
            dashboard.poll(force or recovered)
        elif ready and scan and stack.get_visible_child_name()=="network":
            for name in data["nodes"]:
                if name not in busy:
                    busy.add(name)
                    threading.Thread(target=check, args=(name,), daemon=True).start()
        return False

    stack.connect("notify::visible-child", lambda *_: refresh())
    GLib.timeout_add_seconds(1, poll)
    GLib.timeout_add_seconds(10, lambda: refresh(False))
    if parent is not None:
        win.connect("destroy", lambda *_: stop())
        shell.show_all()
        refresh()
        return shell
    win.connect("destroy", lambda *_: (stop(), Gtk.main_quit()))
    win.show_all()
    refresh()
    Gtk.main()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="gui",
        choices=["gui", "engines", "setup", "network", "snapshot", "status", "ssh", "tunnel", "check", "sync", *MODES],
    )
    parser.add_argument("node", nargs="?")
    parser.add_argument("--local", type=int, default=11435)
    parser.add_argument("--remote", type=int, default=11434)
    args = parser.parse_args()
    if args.action == "setup":
        from network_setup import setup as pairing
        return pairing()
    if args.action == "snapshot":
        from compute_dashboard import load_snapshot
        print(json.dumps(load_snapshot(profile() if args.node else {}, args.node, ssh), indent=2))
        return
    if args.action == "sync":
        os.execvp("sudo", sync_command())
    if args.action in (*MODES, "check"):
        if not installed():
            parser.error("Install the WireGuard helper first")
        os.execvp("sudo", ["sudo", str(HELPER), args.action])
    try:
        data = profile()
    except (ValueError, KeyError, OSError, sp.SubprocessError) as exc:
        if args.action == "status":
            print(local_info())
            print(exc)
            return 1
        if args.action in ("gui","engines"):
            return gui(None, engines=args.action=="engines")
        if args.action != "network":
            parser.error(str(exc))
        if not PROFILE.exists():
            from network_setup import setup as pairing
            return pairing()
        data = setup(exc)
        if not data:
            return
    if data.get("local_hub") and args.action in ("network", "status"):
        if args.action == "network":
            from network_setup import setup as pairing
            return pairing()
        from vpn_devices import devices
        print("Local WireGuard hub", data["hub"], "·", len(devices(data)), "devices")
        return
    if args.action in ("gui", "network", "engines"):
        gui(data, args.action == "network", args.action=="engines")
    elif args.action == "status":
        print(local_info())
        print(status(data))
        ready, message = hub_status(data)
        print(message)
        if not ready:
            state = previous_state(data)
            if state.get("directory_probe") and state.get("mode") != "off" and not data["nodes"]:
                from vpn_devices import devices
                try:
                    return 0 if devices(data) else 1
                except (OSError, ValueError, KeyError, sp.SubprocessError):
                    pass
            return 1
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda name: inspect(data, name), data["nodes"]))
        for name, (ok, msg) in zip(data["nodes"], results):
            print(name, "OK" if ok else "Unavailable", msg)
        return int(not all(ok for ok, _ in results))
    else:
        if not args.node:
            parser.error("Choose a node")
        cmd = (
            forward(data, args.node, args.local, args.remote)
            if args.action == "tunnel"
            else [*ssh(data, args.node, False), args.node]
        )
        os.execvp("ssh", cmd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
