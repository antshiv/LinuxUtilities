"""GTK controls for explicit peer access. All network work runs off the UI thread."""
import subprocess as sp
import threading

import peer_access as access
from compute_nodes import terminal


def show(parent, data, selected=None):
    from gi.repository import Gtk, GLib
    win = Gtk.Dialog(title="Peer access", transient_for=parent, modal=True)
    win.set_name("mesh")
    win.add_button("Close", Gtk.ResponseType.CLOSE)
    win.set_default_size(680, 590 if selected else 360)
    root = win.get_content_area()
    root.set_border_width(18)
    root.set_spacing(12)
    info = Gtk.Label(xalign=0, wrap=True, max_width_chars=68, selectable=True)
    busy = False
    closed = False

    def text(box, value, style="meta"):
        w = Gtk.Label(label=value, xalign=0, wrap=True, max_width_chars=67)
        w.get_style_context().add_class(style)
        box.add(w)
        return w

    def task(work, message):
        nonlocal busy
        if busy:
            return
        busy = True
        info.set_text("Checking access…")
        def done(result):
            nonlocal busy
            busy = False
            if not closed:
                info.set_text(result)
                refresh()
        def worker():
            try:
                work()
                result = message
            except access.ERRORS as exc:
                result = str(exc)
            GLib.idle_add(done, result)
        threading.Thread(target=worker, daemon=True).start()

    def action(box, title, callback):
        btn = Gtk.Button(label=title)
        btn.connect("clicked", lambda *_: callback())
        box.add(btn)
        return btn

    if selected:
        name, addr = selected
        text(root, f"{name}   ·   {addr}     via     {data['hub']}", "ready")
        text(root, "Use trusted SSH aliases for both machines. Their existing keys are checked over WireGuard. No new host keys are accepted.")
        form = Gtk.Grid(column_spacing=12, row_spacing=9)
        form.get_style_context().add_class("quick")
        root.add(form)
        saved = next((g for g in access.grants() if g["ip"] == addr and g["name"] == name), {})
        aliases = access.known_aliases()
        def alias_field(value):
            combo = Gtk.ComboBoxText.new_with_entry()
            for alias in aliases:
                combo.append_text(alias)
            entry = combo.get_child()
            entry.set_placeholder_text("Choose or enter alias")
            entry.set_text(value)
            return combo
        previous_hub = next((g["hub_alias"] for g in access.grants() if g["hub"] == data["hub"]), "")
        hub = alias_field(saved.get("hub_alias", previous_hub))
        peer = alias_field(saved.get("peer_alias", next((a for a in aliases if a.lower() == name.lower()), "")))
        service = Gtk.ComboBoxText()
        for code, label in (("gitea", "Gitea web   ·   3300"), ("cke", "AI API   ·   11434"),
                            ("ssh", "SSH terminal"), ("sftp", "File transfer   ·   SFTP")):
            service.append(code, label)
        port = Gtk.SpinButton.new_with_range(1024, 65535, 1)
        for i, (label, field) in enumerate((("Hub SSH", hub), ("Peer SSH", peer),
                                            ("Service", service), ("Local port", port))):
            form.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
            form.attach(field, 1, i, 1, 1)
        hint = text(root, "")
        def approve():
            code = service.get_active_id()
            g = dict(ip=addr, name=name, hub=data["hub"], interface=data["interface"],
                     peer_alias=peer.get_child().get_text().strip(), hub_alias=hub.get_child().get_text().strip(),
                     service=code, port=port.get_value_as_int())
            if code in access.SERVICES:
                task(lambda: access.enable(g), "Approved. Waiting for service verification.")
            else:
                def launch():
                    access.verified(g)
                    terminal(access.command(g, code))
                task(launch, "Opening one session. Close the terminal to end it.")
        btn = action(root, "Enable", approve)
        btn.get_style_context().add_class("primary")
        def changed(*_):
            code = service.get_active_id()
            saved_service = code in access.SERVICES
            port.set_sensitive(saved_service)
            port.set_value(access.SERVICES.get(code, 1024))
            exists = saved_service and any(g["service"] == code and g["ip"] == addr for g in access.grants())
            btn.set_sensitive(not exists)
            btn.set_label("Already approved  ·  Manage below" if exists else
                          "Enable and reconnect automatically" if saved_service else "Open one session")
            hint.set_text("Opens a port on this computer only. Local applications can reach it. Access persists until revoked."
                          if saved_service else "One session only. No saved access or automatic uploads.")
        service.connect("changed", changed)
        service.set_active(0)

    text(root, "Saved access   ·   This computer", "ready")
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_min_content_height(100)
    root.pack_start(scroll, True, True, 0)
    saved_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    scroll.add(saved_rows)
    root.add(info)
    last = None

    def render(rows):
        nonlocal last
        if closed or rows == last:
            return False
        last = rows
        if selected:
            changed()
        for w in saved_rows.get_children():
            w.destroy()
        if not rows:
            text(saved_rows, "No saved services. Choose a device in Network to approve access.")
        for g, k, state in rows:
            row = Gtk.Box(spacing=8)
            row.get_style_context().add_class("node")
            saved_rows.add(row)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            row.pack_start(col, True, True, 0)
            text(col, f"{g['name']}   ·   {g['service'].upper()}   ·   {state}", "ready")
            text(col, f"{g['ip']}    →    127.0.0.1:{g['port']}")
            if state == "active":
                action(row, "Open", lambda g=g: task(lambda: sp.Popen(access.browser(g, "/")), "Opening service…"))
            else:
                action(row, "Retry", lambda k=k: task(
                    lambda: access.ctl("restart", "--no-block", access.unit(k)), "Retrying…"))
            action(row, "Revoke", lambda k=k: task(lambda: access.revoke(k), "Access revoked."))
        saved_rows.show_all()
        return False

    fetching = False
    def refresh():
        nonlocal fetching
        if closed or fetching:
            return not closed
        fetching = True
        def worker():
            nonlocal fetching
            try:
                rows = []
                for g in access.grants():
                    k = access.key(g["ip"], g["service"])
                    rows.append((g, k, access.state(k)))
                GLib.idle_add(render, rows)
            except access.ERRORS as exc:
                GLib.idle_add(info.set_text, str(exc))
            finally:
                fetching = False
        threading.Thread(target=worker, daemon=True).start()
        return True
    win.show_all()
    refresh()
    timer = GLib.timeout_add_seconds(3, refresh)
    try:
        win.run()
    finally:
        closed = True
        GLib.source_remove(timer)
        win.destroy()
