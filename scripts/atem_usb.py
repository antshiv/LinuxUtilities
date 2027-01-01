"""ATEM Mini Extreme ISO USB adapter for the distribution's OpenSwitcher.

Only the bulk pair of interface 2 is claimed. Never reset the composite
device, set a configuration, or detach audio and webcam drivers.
"""

import argparse
import errno
import gettext
import json
import locale
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path
from typing import ClassVar

try:
    import usb.core
    import usb.util
    from pyatem import command, protocol, transport
except ImportError as exc:
    raise SystemExit(
        "Run linuxutilities atem install to add OpenSwitcher and USB support."
    ) from exc

PID = 0xBE83
SOCKET = "\0linuxutilities-atem-" + str(os.getuid())


def action(name):
    if name == "cut":
        return command.CutCommand(0)
    if name == "auto":
        return command.AutoCommand(0)
    if name in {f"preview-{n}" for n in range(1, 9)}:
        return command.PreviewInputCommand(0, int(name[-1]))
    raise ValueError("Unknown Stream Deck action")


def peer(sock):
    return (
        struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[
            1
        ]
        == os.getuid()
    )


def request(name):
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
        client.settimeout(2)
        client.connect(SOCKET)
        if not peer(client):
            raise PermissionError("Different desktop user")
        client.send(name.encode())
        reply = client.recv(4096)
        if not reply:
            raise ConnectionError("USB switcher closed")
        return json.loads(reply)


class ExtremeUSB(transport.BaseProtocol):
    monitor = False
    show_view = None
    PRODUCTS: ClassVar = {PID: "ATEM Mini Extreme ISO"}

    @classmethod
    def find_device(cls):
        matches = list(usb.core.find(find_all=True, idVendor=0x1EDB, idProduct=PID))
        if len(matches) > 1:
            raise ValueError("Connect only one Mini Extreme ISO")
        return matches[0] if matches else None

    @classmethod
    def device_exists(cls):
        return cls.find_device() is not None

    def __init__(self, port=None):
        super().__init__()
        self.handle = self.find_device()
        self.lock = threading.Lock()
        self.state = {}
        self.server = None
        self.last = 0
        self.initial = None
        self.claimed = False
        self.started = 0

    def close(self):
        if self.server:
            self.server.close()
            self.server = None
        if self.claimed:
            self.claimed = False
            try:
                usb.util.release_interface(self.handle, 2)
            finally:
                usb.util.dispose_resources(self.handle)

    def write(self, data):
        if self.handle.write(2, data, timeout=750) != len(data):
            raise ConnectionError("Short USB write")

    def read(self, timeout=1200):
        return bytes(self.handle.read(0x82, 65536, timeout=timeout))

    def connect(self):
        h = self.handle
        if h is None:
            raise ConnectionError("Connect the ATEM Mini Extreme ISO over USB")
        try:
            interface = h.get_active_configuration()[(2, 0)]
            if interface.bInterfaceClass != 255 or {
                ep.bEndpointAddress for ep in interface if ep.bmAttributes & 3 == 2
            } != {2, 0x82}:
                raise ConnectionError("Unexpected ATEM control interface")
            usb.util.claim_interface(h, 2)
            self.claimed = True
            # A recently closed host session can leave the pair stalled.
            # Retry the handshake only. Never replay a switching command.
            for attempt in range(3):
                try:
                    self.state.clear()
                    for ep in (2, 0x82):
                        h.clear_halt(ep)
                    self.write(bytes.fromhex("0001000100011092"))
                    if self.read() != bytes.fromhex("02000100"):
                        raise ConnectionError("USB handshake failed")
                    self.write(bytes.fromhex("000300010000000000001000"))
                    self.initial = self.frame(2)
                    break
                except usb.core.USBError as exc:
                    if attempt == 2 or exc.errno not in (errno.EPIPE, errno.ETIMEDOUT):
                        raise
                    time.sleep(1.1)
            if (
                self.state.get("model") != "ATEM Mini Extreme ISO"
                or "program" not in self.state
            ):
                raise ConnectionError(
                    "Unexpected switcher identity or missing program state"
                )
            self.last = self.started = time.monotonic()
        except BaseException:
            self.close()
            raise

    def frame(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("No ATEM data")
            header = self.read(max(1, int(remaining * 1000)))
            if header[:1] == b"\x03":
                continue
            if len(header) != 12 or header[:4] != b"\x04\x00\x01\x00":
                raise ConnectionError("Unexpected USB frame")
            length = int.from_bytes(header[4:8], "little")
            if not 8 <= length <= 1048576:
                raise ConnectionError("Invalid ATEM frame size")
            buf = bytearray()
            while len(buf) < length:
                part = self.read()
                if not part or len(buf) + len(part) > length:
                    raise ConnectionError("Incomplete USB payload")
                buf.extend(part)
            data = bytes(buf)
            self.observe(data)
            return data

    def observe(self, data):
        pos = 0
        while pos < len(data):
            if pos + 8 > len(data):
                raise ConnectionError("Short ATEM field")
            n, tag = struct.unpack_from(">H2x4s", data, pos)
            if n < 8 or pos + n > len(data):
                raise ConnectionError("Invalid ATEM field length")
            body = data[pos + 8 : pos + n]
            if tag == b"_pin":
                self.state["model"] = body.split(b"\0")[0].decode("ascii", "replace")
            if tag in (b"PrgI", b"PrvI") and len(body) >= 4 and body[0] == 0:
                self.state["program" if tag == b"PrgI" else "preview"] = int.from_bytes(
                    body[2:4], "big"
                )
            if tag == b"Time":
                self.state["clock_received"] = True
            if tag == b"FASP":
                self.state["fairlight"] = True
            pos += n

    def send_packet(self, packet):
        self._send_packet(packet)

    def _send_packet(self, packet):
        data = bytes(packet.data)
        # GTK emits SuperSource setters as it populates widgets on initial sync.
        if data[4:8] in (b"CSSc", b"CSBP") and time.monotonic() - self.started < 3:
            return
        if self.monitor and data != command.TimeRequestCommand().get_command():
            print("Monitor suppressed", data[4:8], flush=True)
            return
        with self.lock:
            self.write(bytes.fromhex("00040001") + struct.pack(">6xH", len(data)))
            self.write(data)

    def send_action(self, cmd):
        packet = transport.Packet()
        packet.data = cmd.get_command()
        self.send_packet(packet)

    def listen(self):
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.server.bind(SOCKET)
        self.server.listen(4)
        self.server.setblocking(False)

    def service(self):
        if self.server is None:
            return
        try:
            client, _ = self.server.accept()
        except BlockingIOError:
            return
        with client:
            if not peer(client):
                return
            client.settimeout(0.15)
            try:
                name = client.recv(64).decode("ascii")
                if name in ("switcher", "audio") and self.show_view:
                    self.show_view(name)
                elif name != "status":
                    if self.monitor:
                        return
                    self.send_action(action(name))
                client.send(json.dumps(self.state).encode())
            except (ValueError, TimeoutError, BrokenPipeError, ConnectionResetError):
                return

    def receive_packet(self):
        try:
            if self.mark_next_connected:
                self.mark_next_connected = False
                if not self.server:
                    self.listen()
                return transport.ConnectionReady()
            packet = transport.Packet()
            if self.initial is not None:
                packet.data, self.initial = self.initial, None
                return packet
            while True:
                self.service()
                if time.monotonic() - self.last > 0.3:
                    with self.lock:
                        self.write(b"")
                    self.last = time.monotonic()
                try:
                    packet.data = self.frame(0.09)
                except (usb.core.USBTimeoutError, TimeoutError):
                    continue
                return packet
        except OSError as exc:
            print("ATEM USB disconnected:", exc, file=sys.stderr)
            self.close()
            raise SystemExit(1) from exc


def probe():
    link = ExtremeUSB()
    try:
        link.connect()
        link.send_action(command.TimeRequestCommand())
        deadline = time.monotonic() + 2
        while not link.state.get("clock_received"):
            link.frame(deadline - time.monotonic())
        return link.state
    finally:
        link.close()


def launch(view, monitor=False):
    from pyatem import locate

    # Process-local only. Other OpenSwitcher instances retain their own settings.
    protocol.UsbProtocol = locate.UsbProtocol = ExtremeUSB
    ExtremeUSB.monitor = monitor
    folder = Path("/usr/share/switcher")
    if not (folder / "atem.gresource").is_file():
        raise ValueError("Install the distribution OpenSwitcher package")
    os.chdir(folder)
    sys.path.insert(1, str(folder))
    locale.bindtextdomain("openswitcher", "/usr/share/locale")
    gettext.install("openswitcher", "/usr/share/locale")
    locale.textdomain("openswitcher")
    from gi.repository import GLib
    from gtk_switcher import __main__ as app

    # A second launcher invocation brings the existing USB window forward.
    # Never start a second receiver for the same hardware.
    original = app.AtemApplication

    class USBWindow(app.AtemWindow):
        def __init__(self, application, args):
            # This OpenSwitcher version enters Gtk.main inside its constructor.
            application.panel = self
            ExtremeUSB.show_view = staticmethod(
                lambda name: GLib.idle_add(self.show_usb_view, name)
            )
            super().__init__(application, args)

        def show_usb_view(self, name):
            self.mainstack.set_visible_child_name(name)
            self.window.present()

    class USBApplication(original):
        def __init__(self, application_id, flags, args):
            super().__init__("org.linuxutilities.ATEMUSB", flags, args)

        def new_window(self, *_):
            if hasattr(self, "panel"):
                self.panel.show_usb_view(view)
            else:
                USBWindow(self, self.args)

    app.AtemApplication = USBApplication
    sys.argv = ["switcher-control", "0.0.0.0", "--view", view, "--verbose"]
    app.main("LinuxUtilities USB")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "operation",
        nargs="?",
        default="switcher",
        choices=[
            "switcher",
            "audio",
            "status",
            "cut",
            "auto",
            *[f"preview-{n}" for n in range(1, 9)],
        ],
    )
    parser.add_argument("--monitor", action="store_true")
    args = parser.parse_args()
    if args.operation in ("switcher", "audio"):
        try:
            request(args.operation)
        except ConnectionRefusedError:
            launch(args.operation, args.monitor)
        return
    try:
        result = request(args.operation)
    except ConnectionRefusedError:
        if args.operation != "status":
            raise ValueError("Open linuxutilities atem usb first") from None
        result = probe()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"ATEM USB: {exc}")
