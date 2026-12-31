"""Local Terminator bridge. No keystroke recording or persistent terminal history."""
import json
import os
from pathlib import Path
import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import Gtk, GLib
from terminatorlib import plugin
from terminatorlib.terminator import Terminator

AVAILABLE = ["LinuxUtilitiesLive"]
INTERFACE = "org.linuxutilities.Panes"


def state(term):
    if term.is_held_open:
        return "Exited", 0
    try:
        group = os.tcgetpgrp(term.vte.get_pty().get_fd())
        if group <= 0:
            return "Unknown", 0
        name = Path(f"/proc/{group}/comm").read_text().strip()
        if group == term.pid and name in {"bash", "fish", "zsh", "sh", "dash"}:
            return "Shell", group
        return name, group
    except (OSError, AttributeError, TypeError):
        return "Unknown", 0


def leaves(node):
    if isinstance(node, Gtk.Paned):
        for child in node.get_children():
            yield from leaves(child)
    elif hasattr(node, "vte"):
        yield node


def panes():
    for win in Terminator().windows:
        if not win.get_window():
            continue
        for root in win.get_children():
            book = root if isinstance(root, Gtk.Notebook) else None
            for tab, page in enumerate(book.get_children() if book else [root], 1):
                for number, term in enumerate(leaves(page), 1):
                    yield win, book, tab, number, term


class Bridge(dbus.service.Object):
    def __init__(self):
        bus = dbus.SessionBus(private=True, mainloop=DBusGMainLoop())
        # Terminator unloads plugins during splits. Closing this private bus must not exit the app.
        bus.set_exit_on_disconnect(False)
        name = dbus.service.BusName(f"{INTERFACE}.p{os.getpid()}", bus, do_not_queue=True)
        super().__init__(name, "/Panes")
        self.allowed = set()
        self.zoom = None

    def arm(self, term):
        uid = term.uuid.urn
        self.allowed.add(uid)
        if not hasattr(term, "_lu_key"):
            term._lu_key = term.vte.connect("key-press-event", lambda *_: self.allowed.discard(uid))
        GLib.timeout_add_seconds(90, lambda: self.allowed.discard(uid))

    @dbus.service.method(INTERFACE, out_signature="s")
    def List(self):
        rows = []
        for win, book, tab, number, term in panes():
            uid = term.uuid.urn
            status, pid = state(term)
            if status != "Shell":
                self.allowed.discard(uid)
            rows.append(dict(uid=uid, xid=win.get_window().get_xid(), tab=tab, number=number,
                             title=term.vte.get_window_title() or "", status=status, pid=pid,
                             focused=term.vte.has_focus(),
                             allowed=uid in self.allowed, exit=getattr(term, "_lu_exit", None)
                             if term.is_held_open else None))
            if not hasattr(term, "_lu_hook"):
                term._lu_hook = term.vte.connect("child-exited", self.exited, term)
        return json.dumps(rows)

    @staticmethod
    def exited(vte, status, term):
        code = os.waitstatus_to_exitcode(status)
        term._lu_exit = code if code >= 0 else 128 - code

    @dbus.service.method(INTERFACE, in_signature="ssus", out_signature="s")
    def Action(self, uid, action, xid, text):
        for win, book, tab, number, term in panes():
            if term.uuid.urn != uid or win.get_window().get_xid() != xid:
                continue
            if action == "focus" or action == "zoom":
                if book:
                    # The deferred tab switch otherwise refocuses its previous split.
                    book.set_last_active_term(term.uuid)
                    book.set_current_page(tab - 1)
                if action == "zoom" and not win.is_zoomed():
                    win.zoom(term, font_scale=False)
                    if win.is_zoomed():
                        self.zoom = uid
                term.grab_focus()
                GLib.idle_add(term.grab_focus)
            elif action == "restore":
                if self.zoom == uid and win.is_zoomed():
                    win.unzoom()
                    self.zoom = None
            elif action == "tail":
                a = term.vte.get_accessible()
                return a.get_text(max(0, a.get_character_count()-4096), -1).rstrip()[-4096:]
            elif action == "send":
                if (uid not in self.allowed or state(term)[0] != "Shell" or not text.strip()
                        or not text.isprintable() or len(text.encode()) > 2048):
                    raise ValueError("Enable one command in a local shell at an empty prompt")
                self.allowed.remove(uid)
                term.vte.feed_child((text + "\r").encode())
            else:
                raise ValueError("Unknown pane action")
            return "OK"
        raise ValueError("Pane has moved or closed")


class LinuxUtilitiesLive(plugin.MenuItem):
    capabilities = ["terminal_menu"]

    def __init__(self):
        self.bridge = Bridge()

    def callback(self, menuitems, menu, terminal):
        uid = terminal.uuid.urn
        item = Gtk.CheckMenuItem.new_with_label("Linux Utilities · Allow one command at empty prompt")
        item.set_active(uid in self.bridge.allowed)
        def toggle(button):
            if button.get_active():
                self.bridge.arm(terminal)
            else:
                self.bridge.allowed.discard(uid)
        item.connect("toggled", toggle)
        menuitems.append(item)

    def unload(self):
        self.bridge.connection.close()
