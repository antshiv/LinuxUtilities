"""User-level GTK launcher and setup for the desktop-independent tools."""

import argparse
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from desktop_runtime import desktop, keyboard_command, terminal_command

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = ROOT / "scripts/portable-launcher"
TOOLS = [
    (
        "AI Engines",
        "engines",
        "Install a model, run a sample or benchmark Whisper.",
        "Ctrl+Alt+A",
    ),
    ("Compute", "compute", "Inspect this machine and linked SSH nodes.", "Ctrl+Alt+C"),
    ("Infrastructure", "gitea", "Set up WireGuard, Gitea and AI workers.", "Ctrl+Alt+G"),
    ("AI Studio", "lab", "Review speech, documents and datasets.", "Ctrl+Alt+I"),
    ("Voice Studio", "studio", "Record, annotate and prepare agent requests.", ""),
    ("Transcripts", "transcripts", "Copy one of your ten latest dictations.", "Super+B"),
    ("Day Notes", "notes", "Write and search your daily notes.", "Ctrl+Alt+N"),
    ("Mouse", "mouse", "Adjust buttons, pointer speed and scrolling.", "Ctrl+Alt+M"),
    (
        "World Clock",
        "clock",
        "Compare local times and plan meetings across cities.",
        "Ctrl+Alt+Y",
    ),
    (
        "Network",
        "network",
        "Pair a WireGuard device or manage an existing network.",
        "Ctrl+Alt+W",
    ),
    (
        "Hardware",
        "hardware",
        "USB devices, embedded tools, ATEM controls and web apps.",
        "Ctrl+Alt+H",
    ),
    ("Camera", "camera", "Adjust attached V4L2 cameras with v4l-utils.", "Ctrl+Alt+K"),
]


def packages(info):
    families = set((info.get("ID", "") + " " + info.get("ID_LIKE", "")).split())
    if families & {"ubuntu", "debian", "linuxmint"}:
        return "sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 librsvg2-common git"
    if "fedora" in families:
        return "sudo dnf install python3-gobject python3-cairo gtk3 librsvg2 git"
    if "arch" in families:
        return "sudo pacman -S --needed python-gobject python-cairo gtk3 librsvg git"
    return "Install Python 3.11+, PyGObject, GTK 3, Cairo, librsvg and Git."


def check():
    print("Desktop", desktop(), "·", os.getenv("XDG_SESSION_TYPE", "unknown session"))
    try:
        info = platform.freedesktop_os_release()
    except OSError:
        info = {}
    print("Core dependencies", packages(info))
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_foreign("cairo")
        from gi.repository import GdkPixbuf, Gtk

        GdkPixbuf.Pixbuf.new_from_file(str(ROOT / "assets/antshiv/launcher.svg"))
        print("GTK", Gtk.get_major_version(), "· Python", platform.python_version())
    except (ImportError, ValueError, RuntimeError) as exc:
        sys.exit(f"Desktop dependency missing. {exc}")
    if sys.version_info < (3, 11):  # noqa: UP036
        sys.exit("Python 3.11 or later required.")
    try:
        print("Terminal", terminal_command([])[0])
    except FileNotFoundError as exc:
        print(exc)
    for group, cmds in [
        ("AI builds", ["git", "make", "gcc", "g++"]),
        ("Compute", ["ssh", "ip", "wg"]),
        ("Gitea", ["ssh", "ssh-keygen", "git"]),
        ("Camera", ["v4l2-ctl"]),
    ]:
        missing = [c for c in cmds if not shutil.which(c)]
        print(
            group, "·", "missing " + ", ".join(missing) if missing else "tools detected"
        )


def install():
    if os.geteuid() == 0:
        sys.exit("Run --portable as your desktop user.")
    check()
    local = Path.home() / ".local/bin"
    apps = (
        Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
        / "applications"
    )
    local.mkdir(parents=True, exist_ok=True)
    apps.mkdir(parents=True, exist_ok=True)
    target = local / "linuxutilities"
    if os.path.lexists(target) and target.resolve() != LAUNCH:
        target = local / "linuxutilities-portable"
    entry = apps / "linuxutilities-portable.desktop"
    if entry.is_symlink() or (
        entry.exists()
        and "X-LinuxUtilities-Portable=true" not in entry.read_text().splitlines()
    ):
        sys.exit(f"Existing file preserved. {entry}")
    if not os.path.lexists(target):
        target.symlink_to(LAUNCH)
    elif target.resolve() != LAUNCH:
        sys.exit(f"Existing launcher preserved. {target}")
    path = str(target)
    if any(c in path for c in "\n\r"):
        sys.exit("Unsupported newline in launcher path")
    for char in ("\\", '"', "`", "$"):
        path = path.replace(char, "\\" + char)
    path = path.replace("\\", "\\\\").replace("%", "%%")
    entry.write_text(
        '[Desktop Entry]\nType=Application\nName=LinuxUtilities Portable\nX-LinuxUtilities-Portable=true\nIcon=preferences-system\nCategories=Utility;\nExec="'
        + path
        + '"\n'
    )
    print(
        "Launch LinuxUtilities Portable from Applications or run",
        shlex.quote(str(target)),
    )


def command_path():
    for path in [
        Path.home() / ".local/bin/linuxutilities",
        Path.home() / ".local/bin/linuxutilities-portable",
        Path("/usr/bin/linuxutilities"),
    ]:
        if path.resolve() == LAUNCH:
            return str(path)
    return str(LAUNCH)


def gui():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import cke_source
    import network_brand
    import voice_models
    from gi.repository import Gdk, Gtk

    win = Gtk.Window(title="LinuxUtilities")
    win.set_default_size(760, 665)
    network_brand.apply(win)
    win.connect("destroy", Gtk.main_quit)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=20)
    win.add(root)
    network_brand.header(root, "LINUX UTILITIES")
    tabs = Gtk.Stack()
    switch = Gtk.StackSwitcher(stack=tabs, halign=Gtk.Align.CENTER)
    root.add(switch)
    root.pack_start(tabs, True, True, 0)
    status = Gtk.Label(xalign=0, wrap=True, selectable=True)
    root.add(status)

    def page(name):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=4)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(box)
        tabs.add_titled(scroll, name, name)
        return box

    def label(box, text, style="meta"):
        w = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=72)
        w.get_style_context().add_class(style)
        box.pack_start(w, True, True, 0)
        return w

    def row(box):
        line = Gtk.Box(spacing=10)
        line.get_style_context().add_class("node")
        box.add(line)
        return line

    def button(box, name, fn):
        b = Gtk.Button(label=name)

        def clicked(*_):
            try:
                fn()
            except (OSError, ValueError) as exc:
                status.set_text(str(exc))

        b.connect("clicked", clicked)
        box.add(b)
        return b

    home = page("Home")
    label(
        home,
        "Choose a tool to begin. AI Engines prepares C-Kernel-Engine when you install your first model.",
    )
    shortcuts = page("Keyboard shortcuts")
    label(
        shortcuts,
        "Copy a command, then add it as a custom shortcut in your desktop settings. The suggested keys are optional. Check for conflicts before assigning them.",
    )
    settings = keyboard_command()
    if settings:
        button(shortcuts, "Open keyboard settings", lambda: subprocess.Popen(settings))
    else:
        label(
            shortcuts,
            "Open your desktop’s keyboard settings or window manager configuration.",
        )

    def copy(cmd):
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(cmd, -1)
        clipboard.store()
        status.set_text("Copied  ·  " + cmd)

    for title, key, description, keys in [
        ("LinuxUtilities", "", "", "Ctrl+Alt+U"),
        *TOOLS,
    ]:
        args = [command_path()] + ([key] if key else [])
        if key:
            line = row(home)
            b = button(line, title, lambda a=args: subprocess.Popen(a))
            b.set_size_request(155, -1)
            label(line, description)
        line = row(shortcuts)
        label(line, title + "    ·    " + keys)
        button(line, "Copy command", lambda a=args: copy(shlex.join(a)))
    guide = page("Setup & help")
    label(guide, "Start with local AI", "ready")
    label(
        guide,
        "Open AI Engines, select a model and press Enter. Review the memory and disk estimate before downloading. Whisper transcribes speech, Kokoro reads aloud and Indra reads images. Some models need a specific CPU or Python version.",
    )
    label(guide, "Use your terminal", "ready")
    label(
        guide,
        "Run linuxutilities doctor to check tools, linuxutilities engines status for model inventory or linuxutilities compute snapshot for local metrics. Remote nodes require a separate SSH or WireGuard setup.",
    )
    label(guide, "Desktop integration", "ready")
    label(
        guide,
        "Use Keyboard shortcuts to launch these tools from your desktop. The AwesomeWM layout, global X11 overlays and Terminator pane controls belong to the optional full desktop profile.",
    )
    button(
        guide,
        "Open manual",
        lambda: Gtk.show_uri_on_window(
            win, "https://antshiv.github.io/LinuxUtilities/portable.html", 0
        ),
    )
    available = (voice_models.HOME / "cke/.git").exists()
    status.set_text(
        f"{desktop()}   ·   {os.getenv('XDG_SESSION_TYPE', 'Linux')}   ·   CKE pin {cke_source.REVISION[:10]}   ·   "
        + ("local checkout found" if available else "download on first model install")
    )
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--install", action="store_true")
    options = parser.parse_args()
    if options.check:
        check()
    elif options.install:
        install()
    else:
        gui()
