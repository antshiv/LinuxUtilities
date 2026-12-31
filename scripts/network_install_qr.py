#!/usr/bin/python3
"""GitHub download QR and optional short-lived sharing over a trusted LAN."""

import http.server
import io
import ipaddress
import json
from pathlib import Path
import secrets
import subprocess
import threading
import time

from android_release import URL, SHA256, VERSION, bundled


PRIVATE = tuple(
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def interfaces(rows, sysnet=Path("/sys/class/net")):
    """Prefer the active physical Wi-Fi even when a VPN owns the default route."""
    options = []
    for device in rows:
        name = device["ifname"]
        hw = sysnet / name
        if device.get("operstate") != "UP" or not (hw / "device").exists():
            continue
        wifi = (hw / "wireless").exists() or (hw / "phy80211").exists()
        for addr in device.get("addr_info", []):
            if addr.get("family") != "inet" or addr.get("scope") != "global":
                continue
            ip = ipaddress.ip_interface(f"{addr['local']}/{addr['prefixlen']}")
            if ip.network.prefixlen >= 31 or not any(
                ip.network.subnet_of(n) for n in PRIVATE
            ):
                continue
            options.append((not wifi, name, str(ip.ip), ip.network))
    return sorted(options)


def lan():
    rows = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "address", "show", "up"], timeout=3)
    )
    return interfaces(rows)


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
    import gi
    import qrcode

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GdkPixbuf, GLib, Gdk
    import network_brand

    win = Gtk.Window(title="Install on Android • Antshiv Network")
    win.set_keep_above(True)
    win.connect("destroy", lambda *_: Gtk.main_quit())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=20, spacing=10)
    win.add(box)
    network_brand.apply(win)
    network_brand.header(box, f"NETWORK   /   ANDROID {VERSION}")

    def line(text):
        w = Gtk.Label(label=text)
        w.set_line_wrap(True)
        w.set_max_width_chars(56)
        w.set_justify(Gtk.Justification.CENTER)
        box.add(w)
        return w

    line("Scan with your phone’s Camera. Open the APK and choose Install or Update.")
    description = line("")
    image = Gtk.Image()
    box.add(image)
    message = line("")
    actions = Gtk.Box(spacing=10, homogeneous=True)
    box.add(actions)
    copy = Gtk.Button(label="Copy download link")
    share = Gtk.Button(label="Share on local Wi-Fi")
    actions.add(copy)
    actions.add(share)
    note = line("")
    note.set_selectable(True)
    line("This installs the app. Keep your existing WireGuard profile.")
    server = None
    active = None
    link = URL
    expires = 0

    def display(url):
        nonlocal link
        link = url
        buf = io.BytesIO()
        qrcode.make(url, box_size=6, border=4).save(buf, format="PNG")
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(buf.getvalue())
        loader.close()
        image.set_from_pixbuf(loader.get_pixbuf())

    def copy_link(*_):
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(link, -1)
        clipboard.store()
        message.set_text("Download link copied.")

    def stop():
        nonlocal server, active
        if server is not None:
            server.shutdown()
            server.server_close()
            server = None
        active = None

    def public(reason=""):
        stop()
        display(URL)
        description.set_text("GitHub   •   Cellular data or any Wi-Fi")
        message.set_text(reason or "github.com/antshiv/LinuxUtilities")
        share.set_label("Share on local Wi-Fi")
        note.set_text("No connection to this laptop is required.")

    def sent():
        if server:
            message.set_text("APK sent. Open the download on your phone.")

    def toggle(*_):
        nonlocal server, active, expires
        if server:
            public()
            return
        try:
            apk = bundled()
            if apk is None:
                raise ValueError("No local APK. Use the GitHub QR above.")
            options = lan()
            if not options:
                raise ValueError(
                    "No active private Wi-Fi or Ethernet. Use the GitHub QR above."
                )
            active = options[0]
            if len(options) > 1:
                dialog = Gtk.Dialog(
                    title="Choose a trusted network", transient_for=win, modal=True
                )
                dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
                dialog.add_button("Share", Gtk.ResponseType.OK)
                picker = Gtk.ComboBoxText()
                for wired, dev, addr, _net in options:
                    picker.append_text(
                        f"{'Ethernet' if wired else 'Wi-Fi'}   •   {dev}   •   {addr}"
                    )
                picker.set_active(0)
                dialog.get_content_area().add(picker)
                dialog.show_all()
                ok = dialog.run() == Gtk.ResponseType.OK
                active = options[picker.get_active()] if ok else None
                dialog.destroy()
                if not ok:
                    return
            wired, dev, addr, net = active
            server, url = transfer(addr, net, apk, lambda: GLib.idle_add(sent))
            threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
            ).start()
            expires = time.monotonic() + 900
            display(url)
            description.set_text(f"Trusted LAN only   •   {dev}   •   {addr}")
            message.set_text("Connect your phone to the same network.")
            share.set_label("Stop sharing")
            tick()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            public(str(exc))

    def tick():
        if server is None:
            return True
        left = int(expires - time.monotonic())
        try:
            if left <= 0:
                public("Local sharing expired. Showing GitHub download.")
            elif active not in lan():
                public("Network changed. Choose local sharing again to renew.")
            else:
                note.set_text(
                    f"Local link expires in {left // 60}:{left % 60:02}   •   SHA-256 {SHA256[:12]}…"
                )
        except (OSError, ValueError, subprocess.SubprocessError):
            public("Local network unavailable. Showing GitHub download.")
        return True

    copy.connect("clicked", copy_link)
    share.connect("clicked", toggle)
    public()
    GLib.timeout_add_seconds(3, tick)
    win.show_all()
    try:
        Gtk.main()
    finally:
        stop()


if __name__ == "__main__":
    main()
