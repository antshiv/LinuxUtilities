"""Live Awesome tags and Terminator panes. Never derive command targets from titles."""
from collections import Counter
import json
import os
import socket
import re
import time
import subprocess

import dbus
import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib

IFACE = "org.linuxutilities.Panes"


def awesome(lua):
    result = subprocess.run(["awesome-client", lua], capture_output=True, text=True,
                            timeout=2, check=True).stdout
    if 'string "' not in result:
        raise RuntimeError("AwesomeWM is unavailable")
    return result.split('string "', 1)[1].rsplit('"', 1)[0]


def windows():
    positions = awesome("""
    local rows={}
    for _,c in ipairs(client.get()) do
        if c.first_tag then
            table.insert(rows, c.window..':'..c.screen.index..':'..c.first_tag.index)
        end
    end
    return table.concat(rows,',')""")
    tags = {int(x): (int(s), int(w)) for x,s,w in re.findall(r"(\d+):(\d+):(\d+)", positions)}
    out = subprocess.check_output(["wmctrl", "-lp"], text=True, timeout=2)
    result = {}
    for line in out.splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 4:
            xid = int(fields[0], 16)
            if xid in tags:
                result[xid] = dict(xid=xid, screen=tags[xid][0], workspace=tags[xid][1],
                                   owner=int(fields[2]), title=fields[4] if len(fields)>4 else "")
    return result


def children(element):
    for i in range(element.get_child_count()):
        child = element.get_child_at_index(i)
        if child:
            yield child


def terminals(node, tab=1, book=None):
    role = node.get_role_name()
    if role == "terminal":
        yield tab, book, node
    elif role == "page tab list":
        for i, child in enumerate(children(node), 1):
            yield from terminals(child, i, node)
    elif role in ("frame", "split pane", "filler", "page tab", "panel", "scroll pane"):
        for child in children(node):
            yield from terminals(child, tab, book)


def accessibility_ready(bus):
    """libatspi can abort the process on first use if its socket disappeared."""
    try:
        address = os.environ.get("AT_SPI_BUS_ADDRESS") or str(
            bus.get_object("org.a11y.Bus", "/org/a11y/bus", introspect=False)
            .GetAddress(dbus_interface="org.a11y.Bus", timeout=1))
        if not address:
            return False
        # Leave other transports to libatspi.
        if not address.startswith(("unix:path=", "unix:abstract=")):
            return True
        from urllib.parse import unquote
        path = unquote(address.split("=", 1)[1].split(",")[0])
        if address.startswith("unix:abstract="):
            path = "\0" + path
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(0.15)
            probe.connect(path)
        return True
    except (OSError, dbus.DBusException, ValueError):
        return False


def legacy(wins, covered):
    # Older processes have no bridge. Match only a unique PID + exact X11 title.
    for app in children(Atspi.get_desktop(0)):
        if app.get_name().lower() != "terminator":
            continue
        pid = app.get_process_id()
        frames = [f for f in children(app) if f.get_role_name() == "frame"]
        titles = Counter(f.get_name() for f in frames)
        for frame in frames:
            name = frame.get_name()
            matches = [w for w in wins.values() if w["owner"] == pid and w["title"] == name]
            if len(matches) != 1 or titles[name] != 1 or matches[0]["xid"] in covered:
                continue
            win = matches[0]
            count = Counter()
            for tab, book, node in terminals(frame):
                count[tab] += 1
                yield dict(win, tab=tab, number=count[tab], uid=f"{pid}:{node.path}",
                           node=node, book=book, frame=frame, status="Accessible", pid=0,
                           title=node.get_name() or name, allowed=False)


def snapshot(exclude=None, warnings=None):
    wins = windows()
    wins.pop(exclude, None)
    rows = []
    bus = dbus.SessionBus()
    for name in bus.list_names():
        if not name.startswith(IFACE + ".p"):
            continue
        try:
            api = dbus.Interface(bus.get_object(name, "/Panes"), IFACE)
            panes = json.loads(api.List(timeout=1))
        except dbus.DBusException:
            continue
        for pane in panes:
            win = wins.get(pane["xid"])
            if win and name == f"{IFACE}.p{win['owner']}":
                rows.append({**win, **pane, "api":api})
    covered = {row["xid"] for row in rows}
    if wins.keys() - covered:
        ready = accessibility_ready(bus)
        if ready:
            try:
                rows.extend(legacy(wins, covered))
            except GLib.Error:
                ready = False
        if not ready and warnings is not None:
            warnings.append("Accessibility service unavailable. Older terminals appear as windows. Retrying…")
    for win in wins.values():
        if not any(p["xid"] == win["xid"] for p in rows):
            rows.append(dict(win, uid=str(win["xid"]), tab=0, number=0, status="Window",
                             pid=0, allowed=False))
    rows.sort(key=lambda r: (r["workspace"], not r["tab"], r["screen"], r["xid"], r["tab"], r["number"]))
    numbers = {}
    for r in rows:
        group = numbers.setdefault(r["workspace"], {})
        r["window"] = group.setdefault(r["xid"], len(group)+1)
    return rows


def locate(rows, workspace, window, tab, pane):
    found = [r for r in rows if (r["workspace"], r["window"], r["tab"], r["number"])
             == (workspace, window, tab, pane)]
    if len(found) != 1:
        raise ValueError("No matching pane. Check the workspace tree.")
    return found[0]


def action(row, verb, text=""):
    return str(row["api"].Action(row["uid"], verb, row["xid"], text, timeout=2))


def preview(row):
    if "api" in row:
        text = action(row, "tail")
    else:
        node = row["node"]
        text = Atspi.Text.get_text(node, max(0, node.get_character_count()-4096), -1)
    return "\n".join((text or "").rstrip().splitlines()[-12:])


# Start+C is global. Leave all terminal keys alone during inspection.
VISIT = """
local target,home
for _,c in ipairs(client.get()) do
    if c.window==%d then target=c end
    if c.window==%d then home=c end
end
if not target or not home or not target.first_tag then return "Window closed" end
local function show(c)
    c:jump_to()
    c.minimized=false
    client.focus=c
    c:raise()
end
if _G.lu_visit then _G.lu_visit(false) end
local full=target.fullscreen
local function leave(back)
    if _G.lu_visit~=nil then
        _G.lu_visit=nil
        if home.valid then home:disconnect_signal("unmanage",leave) end
        if target.valid then
            target:disconnect_signal("unfocus",leave)
            target:disconnect_signal("unmanage",leave)
            target.fullscreen=full
        end
        if back==true and home.valid then show(home) end
    end
end
show(target)
if %s then
    _G.lu_visit=leave
    target:connect_signal("unfocus",leave)
    target:connect_signal("unmanage",leave)
    home:connect_signal("unmanage",leave)
    target.fullscreen=true
end
return "OK"
"""


def toggle_split(row):
    """Send only Terminator's zoom accelerator to its verified X11 client, even off-tag."""
    from Xlib import display, X, XK, protocol
    from configobj import ConfigObj
    from gi.repository import Gtk
    from pathlib import Path
    config = ConfigObj(str(Path(GLib.get_user_config_dir())/"terminator/config"), interpolation=False)
    shortcut = config.get("keybindings", {}).get("toggle_zoom", "<Shift><Control>x")
    key, mask = Gtk.accelerator_parse(shortcut or "")
    if key != XK.XK_x or int(mask) != X.ControlMask | X.ShiftMask:
        raise RuntimeError("Custom zoom shortcut detected. Use your Terminator pane shortcut.")
    d = display.Display()
    try:
        window = d.create_resource_object("window", row["xid"])
        prop = window.get_full_property(d.intern_atom("_NET_WM_PID"), X.AnyPropertyType)
        if not prop or prop.value[0] != row["owner"] or row["frame"].get_process_id() != row["owner"]:
            raise RuntimeError("Terminator window changed")
        for kind in (protocol.event.KeyPress, protocol.event.KeyRelease):
            event = kind(time=X.CurrentTime, root=d.screen().root, window=window,
                         same_screen=True, child=X.NONE, detail=d.keysym_to_keycode(key),
                         state=int(mask), root_x=1, root_y=1, event_x=1, event_y=1)
            window.send_event(event, event_mask=0)
        d.sync()
    finally:
        d.close()


def wait_until(test):
    for _ in range(24):
        if test():
            return True
        time.sleep(.015)
    return False


def isolated(row):
    row["frame"].clear_cache()
    visible = list(terminals(row["frame"]))
    return len(visible) == 1 and visible[0][2].path == row["node"].path


def restore(row):
    if "api" in row:
        action(row, "restore")
    elif row.pop("split_zoom", False) and isolated(row):
        toggle_split(row)
        wait_until(lambda: not isolated(row))


def visit(row, home, fullscreen):
    result = awesome(VISIT % (int(row["xid"]), int(home), "true" if fullscreen else "false"))
    if result != "OK":
        raise RuntimeError(result)
    try:
        if "api" in row:
            action(row, "zoom" if fullscreen else "focus")
        elif "node" in row:
            if row["book"] and not row["book"].select_child(row["tab"]-1):
                raise RuntimeError("Tab unavailable")
            if row["book"]:
                time.sleep(.12)  # Terminator restores the last focused split via a deferred tab callback.
            if not row["node"].grab_focus():
                raise RuntimeError("Pane could not take focus")
            if fullscreen and len(list(terminals(row["frame"]))) > 1:
                def focused():
                    row["node"].clear_cache()
                    return row["node"].get_state_set().contains(Atspi.StateType.FOCUSED)
                if not wait_until(focused):
                    raise RuntimeError("Cannot confirm pane focus")
                toggle_split(row)
                if not wait_until(lambda: isolated(row)):
                    raise RuntimeError("Terminator did not isolate the selected pane")
                row["split_zoom"] = True
    except Exception:
        if fullscreen:
            awesome('if _G.lu_visit then _G.lu_visit(true) end return "OK"')
        raise
