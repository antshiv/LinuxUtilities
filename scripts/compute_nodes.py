#!/usr/bin/python3
"""WireGuard status, pinned SSH compute nodes and loopback-only forwarding."""

import argparse
import concurrent.futures
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import threading
import time

from wireguard_link import HELPER, STATE, MODES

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


def profile():
    data = json.loads(PROFILE.read_text())
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,15}", data["interface"]):
        raise ValueError("Invalid interface")
    ipaddress.IPv4Address(data["hub"])
    if not isinstance(data["nodes"], dict) or not data["nodes"]:
        raise ValueError("Add at least one SSH alias")
    for alias, addr in data["nodes"].items():
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", alias):
            raise ValueError("Invalid SSH alias")
        ipaddress.IPv4Address(addr)
    return data


def route(data):
    routes = json.loads(
        sp.check_output(["ip", "-j", "-4", "route", "get", data["hub"]], timeout=3)
    )
    if routes[0].get("dev") != data["interface"]:
        raise ValueError("WireGuard route unavailable")


def status(data):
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
        return f"{data['interface']}   ·   {state['mode'].title()}   /   {state['link'].upper()}   ·   Hub {data['hub']}"
    except (OSError, ValueError, sp.SubprocessError, KeyError):
        return "WireGuard offline  ·  Choose Auto to reconnect"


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
    if shutil.which("terminator"):
        return sp.Popen(["terminator", "-u", "-x", *argv])
    return sp.Popen(["x-terminal-emulator", "-e", *argv])


def gui(data):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gdk, GLib
    from vpn_devices import devices

    win = Gtk.Window(title="Antshiv Network • LinuxUtilities")
    win.set_default_size(920, 820)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #compute {background:#101a2a;color:#ecf3fc}
    #compute .title {font-size:23px;font-weight:bold}
    #compute .node {background:#1c2b42;border-radius:10px;padding:13px}
    #compute .meta {color:#b8cbe3}
    #compute .ready {color:#74e4c9}
    #compute .err {color:#ffd18a}
    #compute button {background:#304461;color:white;border:0;border-radius:7px;padding:7px 12px}
    #compute button:hover {background:#426083}
    #compute button.primary {background:#66dbc0;color:#112538;font-weight:bold}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
    win.set_name("compute")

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

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=22)
    win.add(root)
    title = box(root)
    label(title, "Antshiv Network", "title", True)
    button(
        title,
        "Add or revoke",
        lambda: sp.Popen(
            ["/usr/bin/python3", str(Path(__file__).with_name("vpn_devices.py"))]
        ),
    )
    if (
        Path(__file__).resolve().parents[1] / "build/android/AntshivNetwork.apk"
    ).is_file():
        button(
            title,
            "Android QR",
            lambda: sp.Popen(
                [
                    "/usr/bin/python3",
                    str(Path(__file__).with_name("network_install_qr.py")),
                ]
            ),
        )
    button(title, "Refresh", lambda: refresh())
    link = label(root, status(data), "ready")
    modes = box(root)

    def mode(value):
        if not HELPER.is_file():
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

    for value, title in zip(MODES, ("Auto", "Home LAN", "Public VPN", "Disconnect")):
        button(modes, title, lambda v=value: mode(v), value == "auto")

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
    label(modes, "Both routes use WireGuard.")
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    root.pack_start(scroll, True, True, 0)
    cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    scroll.add(cards)
    labels = {}
    state_labels = {}
    by_ip = {ip: name for name, ip in data["nodes"].items()}
    directory_note = label(root, "Checking the VPN directory…")
    layout = None
    metrics = {}

    def copy_ip(ip):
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
                heading = box(col)
                label(heading, name + "    /    " + addr, "ready")
                state_labels[addr] = label(heading, "")
                if alias and not self_node:
                    labels[alias] = label(col, "Checking SSH…")
                    if alias in metrics:
                        display_metrics(alias, metrics[alias])
                button(card, "Copy IP", lambda ip=addr: copy_ip(ip))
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
                    "Recent handshake"
                    if age <= 180
                    else f"Last handshake {age // 60} min ago"
                )
            state_labels[addr].set_text(txt)

    configured = [dict(name=n, ip=a) for n, a in data["nodes"].items()]
    populate(configured, set())
    fetching = False

    def directory_ready(rows, local):
        nonlocal fetching
        fetching = False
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

    label(
        root, "Private AI service   ·   Forward a remote loopback port to this laptop"
    )
    row = box(root)
    picker = Gtk.ComboBoxText()
    for alias in labels:
        picker.append_text(alias)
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
        root, "Start a service on the node first. Closing this window stops the tunnel."
    )

    def poll():
        if tunnel and tunnel.poll() is not None:
            errors = tunnel.stderr.read().splitlines()
            stop()
            note.set_text(errors[-1][:150] if errors else "Tunnel closed.")
        return True

    busy = set()

    def done(name, result):
        busy.discard(name)
        metrics[name] = result
        display_metrics(name, result)

    def check(name):
        GLib.idle_add(done, name, inspect(data, name))

    def refresh():
        nonlocal fetching
        link.set_text(status(data))
        if not fetching:
            fetching = True
            threading.Thread(target=fetch_directory, daemon=True).start()
        for name in data["nodes"]:
            if name not in busy:
                busy.add(name)
                threading.Thread(target=check, args=(name,), daemon=True).start()
        return True

    GLib.timeout_add_seconds(1, poll)
    GLib.timeout_add_seconds(45, refresh)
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
        choices=["gui", "status", "ssh", "tunnel", "check", *MODES],
    )
    parser.add_argument("node", nargs="?")
    parser.add_argument("--local", type=int, default=11435)
    parser.add_argument("--remote", type=int, default=11434)
    args = parser.parse_args()
    if args.action in (*MODES, "check"):
        if not HELPER.exists():
            parser.error("Install the WireGuard helper first")
        os.execvp("sudo", ["sudo", str(HELPER), args.action])
    if not PROFILE.exists():
        message = f"Create {PROFILE} with interface, hub and nodes. See the Control Center guide."
        if args.action == "gui":
            import gi

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk

            dialog = Gtk.MessageDialog(
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.CLOSE,
                text=message,
            )
            dialog.run()
            dialog.destroy()
            return
        parser.error(message)
    data = profile()
    if args.action == "gui":
        gui(data)
    elif args.action == "status":
        print(status(data))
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
