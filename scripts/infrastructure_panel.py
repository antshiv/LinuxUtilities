"""GTK onboarding. Discovery reads metadata. Every write has its own button."""
from pathlib import Path
import subprocess as sp
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
import network_brand
from desktop_runtime import terminal_command
from infrastructure import LU, pairs, snapshot, clone, register


def run(*args):
    result = sp.run([LU, *args], stdin=sp.DEVNULL, capture_output=True, text=True)
    message = (result.stdout + result.stderr).strip()[-600:]
    if result.returncode:
        raise ValueError(message or "Action failed. Check the Network and SSH settings.")
    return message or "Done"


class Panel:
    def __init__(self):
        self.win = Gtk.Window(title="LinuxUtilities · Infrastructure")
        self.win.set_default_size(910, 800)
        self.closed = False
        self.win.connect("destroy", self.close)
        network_brand.apply(self.win)
        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        self.win.add(shell)
        header = network_brand.header(shell, "INFRASTRUCTURE")
        self.refresh = self.button(header, "Refresh", lambda: self.load(False))
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        shell.pack_start(scroll, True, True, 0)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        scroll.add(self.box)
        self.status = self.label(shell, "Checking this device…")
        self.win.show_all()
        self.load(False)

    def close(self, *_):
        self.closed = True
        if Gtk.main_level():
            Gtk.main_quit()

    def label(self, parent, text, style="meta"):
        label = Gtk.Label(label=text, wrap=True, xalign=0, selectable=True, max_width_chars=92)
        label.get_style_context().add_class(style)
        parent.add(label)
        return label

    def section(self, title, description):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        card.get_style_context().add_class("node")
        self.box.add(card)
        self.label(card, title, "ready")
        self.label(card, description)
        row = Gtk.Box(spacing=8)
        card.add(row)
        return row

    def button(self, parent, title, fn):
        button = Gtk.Button(label=title)

        def click(*_):
            try:
                fn()
            except (OSError, ValueError, sp.SubprocessError) as exc:
                self.status.set_text(str(exc))

        button.connect("clicked", click)
        parent.add(button)
        return button

    def launch(self, parent, title, *args):
        return self.button(parent, title, lambda: sp.Popen([LU, *args]))

    def confirm(self, title, text):
        dialog = Gtk.MessageDialog(transient_for=self.win, modal=True,
                                   message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
        dialog.format_secondary_text(text)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        try:
            return dialog.run() == Gtk.ResponseType.OK
        finally:
            dialog.destroy()

    def load(self, discover, task=None):
        self.box.set_sensitive(False)
        self.refresh.set_sensitive(False)
        self.status.set_text("Working…" if task else "Checking connections…" if discover else "Refreshing…")

        def work():
            try:
                message = task() if task else ""
                data = snapshot(discover)
            except Exception as exc:
                GLib.idle_add(self.finish, None, str(exc))
            else:
                GLib.idle_add(self.finish, data, message)

        threading.Thread(target=work, daemon=True).start()

    def finish(self, data, message):
        if self.closed:
            return False
        self.refresh.set_sensitive(True)
        self.box.set_sensitive(True)
        self.status.set_text(message or "Refresh after joining a network or linking SSH access.")
        if data is None:
            return False
        for child in self.box.get_children():
            child.destroy()
        tools = data["missing"]
        row = self.section("01   /   " + data["machine"],
                           "Missing tools · " + ", ".join(tools) if tools else
                           "Git, SSH client, WireGuard and IP tools are installed.")
        if data["install"]:
            def install():
                if self.confirm("Install missing packages?", " ".join(data["install"])):
                    sp.Popen(terminal_command(data["install"]))
            self.button(row, "Install missing tools…", install)
        self.launch(row, "Join or create network", "wireguard", "setup")
        self.launch(row, "Network & SSH", "network")
        self.launch(row, "Compute", "compute")

        lines = [data["network"]]
        if data.get("directory_error"):
            lines.append(data["directory_error"])
        linked = {n["ip"] for n in data["nodes"]}
        lines.extend(f'{n["alias"]}    {n["ip"]}    ·    {n["status"]}' for n in data["nodes"])
        for device in data["devices"]:
            if device["ip"] not in linked:
                kind = "This computer" if device["ip"] in data.get("local_addresses", []) else "Directory only"
                lines.append(f'{device["name"]}    {device["ip"]}    ·    {kind}')
        if not linked:
            lines.append("Join a network, then use Network & SSH → Link SSH host for the hub and primary.")
        row = self.section("02   /   WireGuard and trusted computers", "\n".join(lines))
        self.button(row, "Discover Gitea on linked SSH hosts", lambda: self.load(True)).set_sensitive(bool(linked))
        self.launch(row, "Manual Gitea setup", "forge", "register", "--gui")

        choices = list(pairs(data))
        if choices:
            row = self.section("03   /   Gitea repositories", "Choose a project present on both servers. Registration sends only the public key.")
            combo = Gtk.ComboBoxText(hexpand=True)
            for project, primary, replica in choices:
                combo.append_text(f"{project}   ·   {primary} → {replica}")
            combo.set_active(0)
            row.add(combo)

            def enroll():
                project, primary, replica = choices[combo.get_active()]
                if self.confirm("Register this device for read-only access?", f"{project} on {primary} and {replica}"):
                    self.load(True, lambda: register(project, primary, replica, data))

            self.button(row, "Register read-only key…", enroll)
        elif any(n["status"] != "Linked · unchecked" for n in data["nodes"]):
            self.label(self.box, "No shared managed repositories found. Verify both SSH aliases and the Forge helper.", "err")

        caches = data["caches"]
        text = data.get("cache_error") or ("Automatic fetch every 3 minutes" if data["sync"] else "Automatic fetching off")
        if not caches:
            text += "  ·  No registered caches"
        row = self.section("Git caches", text)
        if caches:
            projects = Gtk.ComboBoxText(hexpand=True)
            for name, state in caches.items():
                projects.append_text(name + "  ·  " + state)
            projects.set_active(0)
            row.add(projects)

            def checkout():
                name = list(caches)[projects.get_active()]
                dialog = Gtk.FileChooserDialog(title="Choose parent folder", transient_for=self.win,
                                               action=Gtk.FileChooserAction.SELECT_FOLDER)
                dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Clone " + name, Gtk.ResponseType.OK)
                try:
                    if dialog.run() == Gtk.ResponseType.OK:
                        parent = Path(dialog.get_filename())
                        self.load(False, lambda: clone(name, parent))
                finally:
                    dialog.destroy()

            self.button(row, "Clone…", checkout)

            def enable():
                if self.confirm("Enable automatic fetching?", "Fetch full Git histories for all registered caches every three minutes. This can use substantial disk space and bandwidth."):
                    self.load(False, lambda: run("forge", "install"))

            if data["sync"]:
                self.button(row, "Fetch all", lambda: self.load(False, lambda: run("forge", "sync")))

                def disable():
                    if self.confirm("Pause automatic fetching?", "Existing caches and current fetches are preserved."):
                        def pause():
                            sp.run(["systemctl", "--user", "disable", "--now",
                                    "linuxutilities-forge.timer"], check=True)
                            return "Automatic fetching paused"
                        self.load(False, pause)
                self.button(row, "Pause…", disable)
            else:
                self.button(row, "Enable auto-fetch…", enable)

        row = self.section("AI compute   /   Native ASR", "Only install trusted release folders. Verify and start a model in AI Engines.")
        self.launch(row, "AI Engines", "engines")
        self.button(row, "Install local worker…", self.worker)
        self.box.show_all()
        return False

    def worker(self):
        dialog = Gtk.FileChooserDialog(title="Choose a trusted worker directory", transient_for=self.win,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Install", Gtk.ResponseType.OK)
        name = Gtk.Entry(placeholder_text="Unique model name, e.g. whisper-tiny")
        dialog.set_extra_widget(name)
        name.show()
        try:
            if dialog.run() == Gtk.ResponseType.OK:
                model, folder = name.get_text().strip(), dialog.get_filename()
                if model and folder:
                    self.load(False, lambda: run("asr", "install", model, folder))
                else:
                    self.status.set_text("Choose a folder and enter a unique worker name.")
        finally:
            dialog.destroy()


def show():
    panel = Panel()
    Gtk.main()
