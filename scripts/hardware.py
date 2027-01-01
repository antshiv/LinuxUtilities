"""Inventory USB hardware without claiming interfaces or opening device streams."""

import argparse
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess as sp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = [
    (
        "Zephyr RTOS",
        "west",
        "Build applications for supported MCU boards.",
        "https://docs.zephyrproject.org/latest/develop/getting_started/index.html",
    ),
    (
        "NXP MCUXpresso IDE",
        "mcuxpressoide",
        "NXP development boards and debug probes.",
        "https://www.nxp.com/design/design-center/software/development-software/mcuxpresso-software-and-tools-/mcuxpresso-integrated-development-environment-ide%3AMCUXpresso-IDE",
    ),
    (
        "TI Code Composer Studio",
        "ccstudio",
        "Texas Instruments MCU development.",
        "https://www.ti.com/tool/download/CCSTUDIO",
    ),
    (
        "Microchip MPLAB X",
        "mplab_ide",
        "PIC, AVR and SAM development.",
        "https://www.microchip.com/en-us/development-tool/mplab-x-ide",
    ),
    (
        "OpenOCD",
        "openocd",
        "Debug probes and board-specific programming.",
        "https://openocd.org/",
    ),
    (
        "PulseView",
        "pulseview",
        "Logic capture with sigrok-supported hardware.",
        "https://sigrok.org/wiki/PulseView",
    ),
    (
        "Saleae Logic 2",
        "Logic",
        "Logic analyzers and protocol decoding.",
        "https://www.saleae.com/downloads",
    ),
    (
        "SIGLENT instruments",
        "",
        "Check model-specific SCPI support before remote control.",
        "https://siglentna.com/operating-tip/siglent-products-support-scpi/",
    ),
]


def read(path):
    try:
        return " ".join(path.read_text(errors="replace").split())[:100]
    except OSError:
        return ""


def inventory(sysroot=Path("/sys"), dev=Path("/dev")):
    usb = []
    for folder in sorted((sysroot / "bus/usb/devices").glob("*")):
        vid, pid = read(folder / "idVendor"), read(folder / "idProduct")
        bus, num = read(folder / "busnum"), read(folder / "devnum")
        if (
            not vid
            or not pid
            or not bus.isdecimal()
            or not num.isdecimal()
            or read(folder / "bDeviceClass") == "09"
        ):
            continue
        path = dev / "bus/usb" / f"{int(bus):03}" / f"{int(num):03}"
        usb.append(
            {
                "id": f"{vid}:{pid}",
                "name": read(folder / "product")
                or read(folder / "manufacturer")
                or "USB device",
                "node": str(path),
                "access": os.access(path, os.R_OK | os.W_OK),
            }
        )
    ports = []
    for pattern in ("ttyACM*", "ttyUSB*", "usbtmc*"):
        for node in sorted(dev.glob(pattern)):
            ports.append(
                {"node": str(node), "access": os.access(node, os.R_OK | os.W_OK)}
            )
    videos = []
    for item in (sysroot / "class/video4linux").glob("video*"):
        if read(item / "index") == "0" and any(
            read(parent / "idVendor") == "1edb" for parent in item.resolve().parents
        ):
            videos.append(str(dev / item.name))
    return {"usb": usb, "ports": ports, "blackmagic_video": sorted(videos)}


SWITCHER_PACKAGES = ("openswitcher", "python3-pyatem", "python3-usb")
SWITCHER_URL = "https://openswitcher.org/"


def usb_ready():
    return (
        bool(shutil.which("switcher-control"))
        and Path("/usr/share/switcher/atem.gresource").is_file()
        and all(importlib.util.find_spec(name) for name in ("pyatem", "usb"))
    )


def can_install():
    return bool(shutil.which("apt-get") and shutil.which("sudo"))


def install_switcher():
    if usb_ready():
        print("OpenSwitcher and the USB libraries are already installed.")
        return 0
    if not can_install():
        print("See", SWITCHER_URL, "for OpenSwitcher installation options.")
        return 1
    print(
        "Optional ATEM packages from your configured repositories:", *SWITCHER_PACKAGES
    )
    print("USB permissions and Stream Deck settings will remain unchanged.")
    if input(
        "Install OpenSwitcher and its dependencies? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        return 0
    result = sp.run(
        [
            "sudo",
            "apt-get",
            "install",
            "--no-install-recommends",
            "--no-remove",
            *SWITCHER_PACKAGES,
        ],
        check=False,
    )
    if result.returncode or not usb_ready():
        print(
            "Could not verify OpenSwitcher USB support. Check package availability or visit",
            SWITCHER_URL,
        )
        return result.returncode or 1
    print("Ready. Open Studio & ATEM with linuxutilities atem.")
    return 0


def usb_control(identifier):
    if identifier == "1edb:be83":
        return "ATEM Mini Extreme ISO  ·  LinuxUtilities USB adapter  ·  interface 2"
    try:
        from pyatem.transport import UsbProtocol
    except ImportError:
        return "USB control unknown · pyatem unavailable"
    ids = getattr(UsbProtocol, "PRODUCTS", None)
    if ids is None:
        return "Check USB support in OpenSwitcher"
    if int(identifier.split(":")[1], 16) not in ids:
        return "USB ID missing from local pyatem · use Ethernet for switching"
    return "USB ID listed · USB control may interrupt webcam audio or video"


def preview(node):
    if node not in inventory()["blackmagic_video"]:
        raise ValueError("Device changed. Refresh the device list.")
    if not shutil.which("fuser"):
        raise ValueError("Install fuser to check whether the camera is busy.")
    if (
        sp.run(["fuser", node], capture_output=True, check=False, timeout=2).returncode
        != 1
    ):
        raise ValueError(
            "Video may already be in use. Check OBS before opening preview."
        )
    sp.Popen(
        [
            "ffplay",
            "-hide_banner",
            "-loglevel",
            "error",
            "-window_title",
            "Blackmagic USB preview",
            "-x",
            "960",
            "-y",
            "540",
            "-f",
            "v4l2",
            node,
        ]
    )


def zephyr_command(project, board):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_@./+-]*", board) or ".." in board:
        raise ValueError("Enter a Zephyr board target, including any qualifiers.")
    if not project or not (Path(project) / "CMakeLists.txt").is_file():
        raise ValueError("Choose the application folder containing CMakeLists.txt.")
    return shlex.join(
        ["west", "build", "-b", board, "-d", str(Path(project) / "build"), project]
    )


def gui(tab):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import network_brand
    from gi.repository import Gdk, GLib, Gtk

    win = Gtk.Window(title="LinuxUtilities • Hardware")
    win.set_default_size(860, 650)
    win.connect("destroy", Gtk.main_quit)
    network_brand.apply(win)
    css = Gtk.CssProvider()
    css.load_from_data(
        b"#compute stackswitcher button:checked { background:#93dbba; color:#10231c; }"
    )
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
    )
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=18, spacing=14)
    win.add(root)
    header = network_brand.header(root, "HARDWARE")
    stack = Gtk.Stack()
    root.add(Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.CENTER))
    root.pack_start(stack, True, True, 0)
    status = Gtk.Label(xalign=0, wrap=True)
    root.add(status)

    def button(box, title, fn):
        b = Gtk.Button(label=title, valign=Gtk.Align.CENTER)

        def click(*_):
            try:
                fn()
            except (OSError, ValueError, sp.SubprocessError, GLib.Error) as exc:
                status.set_text(str(exc))

        b.connect("clicked", click)
        box.add(b)
        return b

    def page(key, title):
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=5)
        scroll.add(box)
        stack.add_titled(scroll, key, title)
        return box

    def row(box, title, detail):
        line = Gtk.Box(spacing=10)
        line.get_style_context().add_class("node")
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        for s, style in [(title, "ready"), (detail, "meta")]:
            label = Gtk.Label(
                label=s, xalign=0, wrap=True, max_width_chars=65, selectable=True
            )
            label.get_style_context().add_class(style)
            text.add(label)
        line.pack_start(text, True, True, 0)
        box.add(line)
        return line

    def link(line, url, title="Guide"):
        button(line, title, lambda: Gtk.show_uri_on_window(win, url, 0))

    def launch(line, title, argv):
        b = button(line, title, lambda: sp.Popen(argv))
        if not shutil.which(argv[0]):
            b.set_sensitive(False)
            b.set_tooltip_text("Missing executable · " + argv[0])
        return b

    devices = page("hardware", "Connected devices")
    studio = page("atem", "Studio & ATEM")
    embedded = page("embedded", "Embedded & instruments")
    web = page("web", "Web apps")

    def setup_action(line, title, argv, ready):
        def start():
            from desktop_runtime import terminal_command

            terminal = sp.Popen(terminal_command(argv))
            status.set_text(
                "Follow the terminal prompts. Press Refresh if the panel does not update."
            )
            action.set_sensitive(False)

            def check():
                if not action.get_parent():
                    return False
                if terminal.poll() is not None or ready():
                    refresh()
                    return False
                return True

            GLib.timeout_add_seconds(2, check)

        action = button(line, title, start)

    def offer_install(line, title):
        if can_install():
            setup_action(
                line,
                title,
                [
                    "/usr/bin/python3",
                    str(Path(__file__).resolve()),
                    "atem",
                    "--install",
                    "--wait",
                ],
                usb_ready,
            )
        else:
            link(line, SWITCHER_URL, "Get OpenSwitcher")

    def refresh():
        for box in (devices, studio):
            for child in box.get_children():
                child.destroy()
        info = inventory()
        status.set_text(
            f"{len(info['usb'])} USB devices   ·   {len(info['ports'])} serial or USBTMC ports   ·   Refresh after connecting a device"
        )
        row(
            devices,
            "Access for this user",
            "Raw USB permissions and webcam or serial access are separate. A driver can expose a working device even when direct USB writes are restricted.",
        )
        launch(
            row(devices, "Mouse", "Test buttons and customize USB and Bluetooth mice."),
            "Customize",
            [str(ROOT / "linuxutilities"), "mouse"],
        )
        for port in info["ports"]:
            row(
                devices,
                port["node"],
                "Read and write available"
                if port["access"]
                else "Check device permissions or group membership",
            )
        for dev in info["usb"]:
            access = "Raw USB read/write" if dev["access"] else "Raw USB restricted"
            row(devices, dev["name"], f"{dev['id']}   ·   {dev['node']}   ·   {access}")
        installed = shutil.which("switcher-control")
        line = row(
            studio,
            "OpenSwitcher",
            "Control an ATEM over Ethernet or use a supported USB device below."
            if installed
            else "Optional ATEM control for Ethernet and USB. Install only if you use a switcher.",
        )
        if installed:
            launch(line, "OpenSwitcher · Ethernet", ["switcher-control"])
        else:
            offer_install(line, "Install OpenSwitcher")
        link(line, "https://docs.openswitcher.org/manual/overview.html")
        for dev in info["usb"]:
            ident = dev["id"]
            if not ident.startswith("1edb:"):
                continue
            line = row(studio, "Blackmagic  ·  " + ident, usb_control(ident))
            if ident == "1edb:be83":
                base = [str(ROOT / "linuxutilities"), "atem", "usb"]
                if not installed:
                    continue
                if not usb_ready():
                    offer_install(line, "Install USB support")
                elif dev["access"]:
                    launch(line, "OpenSwitcher · USB", base)
                    launch(line, "USB audio", [*base, "audio"])
                else:
                    setup_action(
                        line,
                        "Enable USB access",
                        [*base, "setup"],
                        lambda path=dev["node"]: os.access(path, os.R_OK | os.W_OK),
                    )
        if not info["blackmagic_video"]:
            row(studio, "USB video", "No Blackmagic V4L2 capture device detected.")
        for node in info["blackmagic_video"]:
            line = row(
                studio,
                "USB video  ·  " + node,
                "View the current program output. Preview opens a video stream without changing the switcher input.",
            )
            button(line, "Preview", lambda n=node: preview(n)).set_sensitive(
                bool(shutil.which("ffplay"))
            )
        decks = [
            d["name"]
            for d in info["usb"]
            if d["id"].startswith("0fd9:") and "stream deck" in d["name"].lower()
        ]
        line = row(studio, "Elgato", ", ".join(decks) or "No Stream Deck detected")
        app = "com.core447.StreamController"
        if any(
            (p / "app" / app).is_dir()
            for p in [Path.home() / ".local/share/flatpak", Path("/var/lib/flatpak")]
        ):
            launch(line, "StreamController", ["flatpak", "run", app])
            launch(line, "XL key guide", [str(ROOT / "linuxutilities"), "deck", "show"])
        else:
            link(
                line,
                "https://flathub.org/apps/com.core447.StreamController",
                "Get StreamController",
            )
        line = row(
            studio,
            "Capture & sound",
            "Check sources, recording levels and the active microphone.",
        )
        launch(line, "OBS", ["obs"])
        launch(line, "Audio mixer", ["pavucontrol"])
        launch(line, "Camera", [str(ROOT / "linuxutilities"), "camera"])
        devices.show_all()
        studio.show_all()

    button(header, "Refresh", refresh)
    refresh()
    row(
        embedded,
        "Zephyr build",
        "Choose a trusted application and board. Paste the command into a terminal in your active Zephyr workspace. Building leaves the device untouched.",
    )
    controls = Gtk.Box(spacing=8)
    embedded.add(controls)
    chooser = Gtk.FileChooserButton(
        title="Select Zephyr application", action=Gtk.FileChooserAction.SELECT_FOLDER
    )
    controls.pack_start(chooser, True, True, 0)
    board = Gtk.Entry(placeholder_text="Board target")
    controls.add(board)

    def copy_build():
        cmd = zephyr_command(chooser.get_filename(), board.get_text().strip())
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(cmd, -1)
        clipboard.store()
        status.set_text("Copied  ·  " + cmd)

    button(controls, "Copy build command", copy_build)
    for title, command, desc, url in TOOLS:
        exe = shutil.which(command) if command else None
        line = row(
            embedded,
            title,
            desc + ("  ·  " + (exe or command + " not on PATH") if command else ""),
        )
        if exe and command not in ("west", "openocd"):
            launch(line, "Open", [exe])
        link(
            line,
            url,
            "Vendor" if command not in ("west", "openocd", "pulseview") else "Guide",
        )
    for name, file, detail in [
        (
            "Presenter Canvas",
            "presenter_canvas",
            "Draw and edit shapes on a local whiteboard.",
        ),
        ("Storyboard", "presenter_storyboard", "Play scripted presentation scenes."),
        ("Teleprompter", "teleprompter", "Read a script in the browser."),
    ]:
        launch(row(web, name, detail), "Launch", [str(ROOT / f"launch_{file}.sh")])
    win.show_all()
    stack.set_visible_child_name(tab)
    Gtk.main()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tab", choices=["hardware", "embedded", "atem", "web"])
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args()
    if args.install:
        if args.tab != "atem" or args.status:
            parser.error("Use linuxutilities atem install")
        try:
            code = install_switcher()
            if code and args.wait:
                input("Press Enter to close.")
        except (EOFError, KeyboardInterrupt):
            code = 1
        raise SystemExit(code)
    if args.status:
        print(json.dumps(inventory(), indent=2))
    else:
        gui(args.tab)
