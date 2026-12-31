#!/usr/bin/python3
"""Short-lived, token-protected transfer of the built Android APK over a trusted LAN."""

import hashlib
import http.server
import io
import ipaddress
import json
from pathlib import Path
import secrets
import subprocess
import threading
import time

import gi
import qrcode

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GdkPixbuf, GLib
from compute_nodes import PROFILE
import network_brand


def lan():
    config = json.loads(PROFILE.with_name("enrollment.json").read_text())
    hub = ipaddress.IPv4Address(config["lan"])
    route = json.loads(
        subprocess.check_output(["ip", "-4", "-j", "route", "get", str(hub)])
    )[0]
    source = ipaddress.IPv4Address(route["prefsrc"])
    if "gateway" in route or not source.is_private or source.is_loopback:
        raise ValueError("Connect to your trusted home LAN first.")
    info = json.loads(
        subprocess.check_output(["ip", "-4", "-j", "addr", "show", "dev", route["dev"]])
    )[0]
    for a in info["addr_info"]:
        net = ipaddress.ip_network(f"{a['local']}/{a['prefixlen']}", strict=False)
        if source in net and hub in net and net.is_private:
            return str(source), net
    raise ValueError("No shared private subnet. Use a USB file transfer instead.")


def transfer(address, network, apk, success):
    token = "/" + secrets.token_urlsafe(24) + "/AntshivNetwork.apk"

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            if ipaddress.ip_address(
                self.client_address[0]
            ) not in network or not secrets.compare_digest(
                self.path.encode(), token.encode()
            ):
                self.send_error(404)
                return False
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header(
                "Content-Disposition", 'attachment; filename="AntshivNetwork.apk"'
            )
            self.send_header("Content-Length", str(len(apk)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return True

        def do_GET(self):
            if self.do_HEAD():
                self.wfile.write(apk)
                self.wfile.flush()
                success()

    server = http.server.ThreadingHTTPServer((address, 0), Handler)
    return server, f"http://{address}:{server.server_port}{token}"


def main():
    apk = (
        Path(__file__).resolve().parents[1] / "build/android/AntshivNetwork.apk"
    ).read_bytes()
    addr, net = lan()
    win = Gtk.Window(title="Antshiv Network • Android install")
    win.set_keep_above(True)
    win.connect("destroy", lambda *_: Gtk.main_quit())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=24, spacing=10)
    win.add(box)

    def line(text):
        w = Gtk.Label(label=text)
        box.add(w)
        return w

    network_brand.apply(win)
    network_brand.header(box, "NETWORK   /   ANDROID 1.2")
    line("Connect your Pixel to this Wi-Fi and scan with Camera.")
    line("This code downloads the app. Keep your WireGuard profile.")
    message = Gtk.Label()
    server, url = transfer(
        addr,
        net,
        apk,
        lambda: GLib.idle_add(
            message.set_text, "APK sent. Open the download on your phone."
        ),
    )
    image = io.BytesIO()
    qrcode.make(url, box_size=7, border=4).save(image, format="PNG")
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(image.getvalue())
    loader.close()
    box.add(Gtk.Image.new_from_pixbuf(loader.get_pixbuf()))
    box.add(message)
    line("SHA-256   " + hashlib.sha256(apk).hexdigest()[:16] + "…")
    timer = line("")
    expires = time.monotonic() + 900

    def tick():
        left = int(expires - time.monotonic())
        if left <= 0:
            win.destroy()
            return False
        timer.set_text(f"Local download closes in {left // 60}:{left % 60:02}")
        return True

    tick()
    GLib.timeout_add_seconds(1, tick)
    close = Gtk.Button(label="Stop sharing")
    close.connect("clicked", lambda *_: win.destroy())
    box.add(close)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        win.show_all()
        Gtk.main()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        dialog = Gtk.MessageDialog(
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
            text=str(exc),
        )
        dialog.run()
        dialog.destroy()
