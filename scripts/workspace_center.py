#!/usr/bin/python3
"""Linux Utilities live workspace navigator for AwesomeWM and Terminator."""
import sys
import re
from pathlib import Path
import subprocess
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gio, Gdk, GLib
import workspace_live as live
from workspace_graph import RouteGraph
from workspace_breaks import BreakControls, launch as break_action
from workspace_agents import Agents

SIZE_FILE = Path(GLib.get_user_config_dir()) / "linuxutilities" / "text-percent"
SIZES = (90, 100, 110, 125, 140, 150)


def read_size():
    try:
        value = int(SIZE_FILE.read_text())
        if value in SIZES:
            return value
    except (OSError, ValueError):
        pass
    return 125


STYLE = b"""
entry, combobox, button {font-size:11pt}
.snapshot {font-family:monospace; font-size:10pt; color:#b5f6dd}

window, dialog {background:#0c1422; color:#e5edf8}
headerbar {background:#152337; color:#f2f6ff; border:0; box-shadow:none}
.card {background:#142135; border:1px solid #2b4059; border-radius:14px; padding:15px}
label {color:#d6e4f7; font-size:11pt}
.title {color:white; font-size:17pt; font-weight:bold}
.eyebrow {color:#70deec; font-size:10pt; font-weight:bold; letter-spacing:1px}
.dim {color:#a7bdd5; font-size:10pt}
button, entry {color:#e3eefc; background:#1b2f46; border:1px solid #364e68; border-radius:8px;
 padding:9px; box-shadow:none; text-shadow:none}
button:hover, button.active, button:checked {background:#164352; border-color:#4cd4e4}
button.primary {background:#60dbe5; border-color:#60dbe5}
button.primary label {color:#0c2130; font-weight:bold}
button.graph-tool {padding:3px 7px; min-width:18px; min-height:24px}
button.graph-tool label {font-size:10pt}
.graph {background:#101d2e; padding:10px}
button:disabled, entry:disabled {opacity:0.55}
treeview, textview, textview text {background:#0d1929; color:#ccdef1; font-size:11pt}
treeview {border-radius:8px; -GtkTreeView-vertical-separator:12}
treeview:selected {background:#205067; color:white}
textview text {color:#97ebce; font-family:monospace; font-size:10pt}
paned separator {background:#253a51; min-width:4px}
"""


def label(text="", style="", wrap=False):
    w = Gtk.Label(label=text, xalign=0)
    if style:
        w.get_style_context().add_class(style)
    if wrap:
        w.set_line_wrap(True)
        w.set_max_width_chars(26)
    else:
        w.set_ellipsize(3)
    return w


def box(vertical=True, style="", gap=10):
    w = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=gap)
    if style:
        w.get_style_context().add_class(style)
    return w


def add(parent, child, expand=False):
    parent.pack_start(child, expand, expand, 0)
    return child


def button(parent, name, callback, primary=False, expand=False):
    b = Gtk.Button(label=name)
    b.connect("clicked", lambda _: callback())
    if primary:
        b.get_style_context().add_class("primary")
    return add(parent, b, expand)


def scroll(parent, child):
    sw = Gtk.ScrolledWindow()
    sw.add(child)
    return add(parent, sw, True)


def describe(r):
    if not r["tab"]:
        return "Application"
    if r.get("exit") is not None:
        return f"Exit {r['exit']}"
    return r["status"]


class Center(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.linuxutilities.WorkspaceCenter",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.rows = []
        self.selected = self.visiting = self.signature = None
        self.rebuilding = False

    def do_startup(self):
        Gtk.Application.do_startup(self)
        talk = Gio.SimpleAction.new("talk", GLib.VariantType.new("u"))
        talk.connect("activate", lambda _,param:self.dictate(param.get_uint32()))
        self.add_action(talk)

    def on_voice_key(self, win, event):
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        if mods != Gdk.ModifierType.CONTROL_MASK or event.keyval not in (Gdk.KEY_v,Gdk.KEY_V):
            return False
        focus = win.get_focus()
        if isinstance(focus, Gtk.Editable) or isinstance(focus, Gtk.TextView) and focus.get_editable():
            return False
        self.dictate()
        return True

    def dictate(self, source=None):
        xid = self.win.get_window().get_xid()
        if (source is not None and source != xid) or not self.win.is_active() or self.gallery:
            return
        row = self.current()
        if not row or not row["tab"]:
            self.info.set_text("Select a Terminator pane in the tree or graph to dictate.")
            return
        args = [sys.executable, str(Path(__file__).with_name("voice_overlay.py")), "overlay",
                "--from-center", str(xid), "--active-window", str(row["xid"]),
                "--route-uid", row["uid"]]
        try:
            subprocess.Popen(args)
        except OSError as exc:
            self.error(exc)

    def do_command_line(self, command):
        args = command.get_arguments()[1:]
        if args in (["--breaks"], ["--rest"]):
            break_action("settings" if args == ["--breaks"] else "rest")
            return 0
        if not self.get_windows() or args != ["--speak"]:
            self.activate()
        if args == ["--comfort"]:
            self.comfort.set_active(True)
            return 0
        if args == ["--speak"]:
            self.agents.speak()
            return 0
        if args:
            try:
                if args[0] != "--visit" or len(args) != 5:
                    raise ValueError("Use --visit WORKSPACE WINDOW TAB PANE")
                self.refresh()
                r = live.locate(self.rows, *map(int, args[1:]))
                self.choose(r["uid"])
                GLib.timeout_add(250, self.go, True)
            except Exception as exc:
                self.error(exc)
                return 1
        return 0

    def switch_app(self, args):
        try:
            subprocess.Popen([str(Path(__file__).resolve().parents[1] / "linuxutilities"), *args])
            self.win.iconify()
        except OSError as exc:
            self.error(exc)

    def do_activate(self):
        if self.get_windows():
            self.win.deiconify()
            self.win.present()
            return
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css, 600)
        self.win = Gtk.ApplicationWindow(application=self, title="Workspace Command Center")
        self.win.set_role("linuxutilities-workspace-center")
        self.win.connect("key-press-event", self.on_voice_key)
        self.win.set_default_size(1190, 705)
        self.win.connect("delete-event", self.close)
        self.win.connect("focus-in-event", self.returned)
        head = Gtk.HeaderBar(title="Workspace Command Center", subtitle="Linux Utilities   /   AwesomeWM")
        head.set_show_close_button(True)
        self.size = Gtk.ComboBoxText()
        for value in SIZES:
            self.size.append_text(f"Text {value}%")
        self.size.set_tooltip_text("Text size for Linux Utilities")
        head.pack_start(self.size)
        for caption, route in (("Home", ["--home"]), ("AI Lab", ["lab"])):
            link = Gtk.Button(label=caption)
            link.connect("clicked", lambda _, args=route: self.switch_app(args))
            head.pack_start(link)
        self.comfort = Gtk.ToggleButton(label="Eye Comfort")
        self.comfort.set_tooltip_text("Larger text and spoken break reminders for this session. Toggle again to restore.")
        self.comfort.connect("toggled", self.toggle_comfort)
        head.pack_end(self.comfort)
        self.win.set_titlebar(head)
        body = box(gap=14)
        body.set_border_width(16)
        self.win.add(body)
        bar = add(body, box(False, gap=6))
        self.tags = [button(bar, f"W{i}", lambda i=i:self.jump(i)) for i in range(1,10)]
        self.counts = add(bar, label("", "eyebrow"), True)
        self.snaps = button(bar, "Snapshots", self.snapshots)
        self.snaps.set_tooltip_text("Read recent terminal text for all panes in this view, including other tabs")
        self.gallery = None
        button(bar, "+ Terminal", self.new_terminal)
        button(bar, "Refresh", self.refresh)
        split = add(body, Gtk.Paned(), True)
        left = box(style="card")
        split.pack1(left, False, False)
        split.set_position(305)
        right = Gtk.Paned()
        split.pack2(right, True, False)
        self.all_routes = False
        add(left, label("WORKSPACE TREE", "eyebrow"))
        self.model = Gtk.TreeStore(str, str)
        self.tree = Gtk.TreeView(model=self.model, headers_visible=False)
        self.tree.set_enable_tree_lines(True)
        cell = Gtk.CellRendererText(ellipsize=3)
        self.tree.append_column(Gtk.TreeViewColumn("Workspace", cell, text=0))
        self.tree.get_selection().connect("changed", self.changed)
        self.tree.connect("row-activated", lambda *_: self.go(True))
        scroll(left, self.tree)
        add(left, label("Double-click a pane to inspect", "dim"))
        middle = box(style="card")
        right.pack1(middle, True, False)
        middle.get_style_context().add_class("graph")
        tools = add(middle, box(False, gap=5))
        self.heading = add(tools, label("LIVE ROUTES", "eyebrow"), True)
        zoom = label("100%", "dim")
        zoom.set_width_chars(5)
        self.flow = RouteGraph(self.select_graph, lambda:self.go(True), zoom)
        self.overview = button(tools, "All", self.toggle_routes)
        self.overview.set_tooltip_text("Show destinations across all workspaces")
        minus = button(tools, "−", lambda:self.flow.magnify(1/1.2))
        add(tools, zoom)
        plus = button(tools, "+", lambda:self.flow.magnify(1.2))
        fit = button(tools, "Fit", self.flow.fit)
        for control in (minus,plus,fit,self.overview):
            control.get_style_context().add_class("graph-tool")
        add(middle, self.flow, True)
        self.route = add(middle, label("", "dim"))
        actions = add(middle, box(False))
        self.inspect = button(actions, "Inspect fullscreen   ↗", lambda:self.go(True), True, True)
        self.focus = button(actions, "Focus and stay", lambda:self.go(False), expand=True)
        side = box(style="card")
        right.pack2(side, False, False)
        for caption, pane in (("Tree", left), ("Runner", side)):
            toggle = Gtk.ToggleButton(label=caption, active=True)
            toggle.connect("toggled", lambda btn, target=pane: target.set_visible(btn.get_active()))
            head.pack_end(toggle)
        side.set_size_request(300, -1)
        add(side, label("COMMAND RUNNER", "eyebrow"))
        self.target = add(side, label())
        self.mic = button(side, "Dictate   ·   Start+V", self.dictate, True)
        self.mic.set_tooltip_text("Start+V or Ctrl+V opens voice input for this pane. Ctrl+V pastes in the command field.")
        self.entry = add(side, Gtk.Entry(placeholder_text="One shell command"))
        self.send = button(side, "Review command…", self.review)
        self.tip = add(side, label("", "dim", True))
        self.watch = add(side, Gtk.CheckButton(label="Live preview  ·  last 12 lines"))
        self.watch.connect("toggled", self.tail)
        self.output = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.CHAR,
                                   left_margin=10, right_margin=10, top_margin=10)
        scroll(side, self.output)
        self.access_notice = add(body, label("", "dim"))
        self.access_notice.set_no_show_all(True)
        self.info = add(body, label("Select a pane   ·   Start+V or Ctrl+V to dictate   ·   Double-click to inspect   ·   Start+C to return", "dim"))
        self.size.connect("changed", self.resize_text)
        self.size.set_active(SIZES.index(read_size()))
        activity = box(False, gap=7)
        add(body, activity)
        body.reorder_child(activity, 1)
        self.agents = Agents(self, activity)
        self.breaks = BreakControls(self.win, activity)
        self.win.maximize()
        self.win.show_all()
        self.win.present()
        self.refresh()
        GLib.timeout_add(1800, self.refresh)

    def toggle_comfort(self, button):
        if button.get_active():
            break_action("comfort-on")
            self.info.set_text("Eye Comfort on   ·   Larger text and spoken reminders   ·   Click again to restore")
        else:
            break_action("comfort-off")
            self.info.set_text("Restored your text and reminder preferences.")
        self.resize_text(self.size)

    def resize_text(self, combo):
        value = SIZES[combo.get_active()]
        display_size = max(value, 140) if self.comfort.get_active() else value
        self.flow.text_scale = display_size / 100
        self.flow.queue_draw()
        sheet = re.sub(rb"(\d+)pt", lambda m: f"{int(m[1])*display_size/100:.2f}pt".encode(), STYLE)
        self.css.load_from_data(sheet)
        if read_size() != value:
            try:
                SIZE_FILE.parent.mkdir(parents=True, exist_ok=True)
                GLib.file_set_contents(str(SIZE_FILE), str(value).encode())
            except (OSError, GLib.Error) as exc:
                self.error(exc)

    def snapshots(self):
        # An explicit, transient capture. Never log, persist or execute the buffer.
        dialog = Gtk.Dialog(title="Pane snapshots", transient_for=self.win, modal=True)
        self.gallery = dialog
        dialog.set_default_size(min(1120, self.win.get_allocated_width()-60),
                                min(800, self.win.get_allocated_height()-60))
        dialog.add_button("Refresh snapshots", Gtk.ResponseType.APPLY)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        body = dialog.get_content_area()
        body.set_border_width(14)
        add(body, label("Recent terminal text  ·  includes inactive tabs  ·  discarded on close", "dim"))
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        scroll(body, grid)
        choice = []
        def select(uid):
            choice.append(uid)
            dialog.response(Gtk.ResponseType.OK)
        try:
            while True:
                for item in grid.get_children():
                    item.destroy()
                cols = 2 if dialog.get_allocated_width() >= 880 or self.win.get_allocated_width() >= 980 else 1
                for i,row in enumerate(r for r in self.flow.rows if r["tab"]):
                    card = box(style="card")
                    grid.attach(card, i%cols, i//cols, 1, 1)
                    card.set_hexpand(True)
                    title = f"W{row['workspace']}   /   Window {row['window']}   /   Tab {row['tab']}   /   Pane {row['number']}"
                    button(card, title, lambda uid=row["uid"]:select(uid))
                    try:
                        lines = live.preview(row).splitlines()[-7:]
                    except Exception:
                        lines = ["Preview unavailable"]
                    for line in lines or ["No visible text"]:
                        add(card, label(line.expandtabs(4), "snapshot"))
                dialog.show_all()
                if dialog.run() != Gtk.ResponseType.APPLY:
                    break
        finally:
            dialog.destroy()
            self.gallery = None
        self.refresh()
        if choice:
            self.choose(choice[0])

    def new_terminal(self):
        try:
            subprocess.Popen(["terminator", "--no-dbus"])
        except OSError as exc:
            self.error(exc)

    def error(self, exc):
        self.info.set_text("⚠  " + str(exc).splitlines()[0][:160])

    def restore(self):
        r, self.visiting = self.visiting, None
        if r:
            try:
                live.restore(r)
            except Exception as exc:
                self.error(exc)

    def returned(self, *_):
        if self.visiting:
            GLib.idle_add(self.after_return)
        return False

    def after_return(self):
        if self.visiting and self.win.is_active():
            self.refresh()
        return False

    def close(self, *_):
        self.restore()
        return False

    def refresh(self):
        if self.gallery:
            return True
        size = SIZES.index(read_size())
        if size != self.size.get_active():
            self.size.set_active(size)
        try:
            if self.visiting:
                if live.awesome('return _G.lu_visit and "yes" or "no"') == "yes":
                    return True
                self.restore()
            warnings = []
            self.rows = live.snapshot(self.win.get_window().get_xid(), warnings=warnings)
            self.access_notice.set_text(warnings[0] if warnings else "")
            self.access_notice.set_visible(bool(warnings))
            signature = [tuple(r.get(k) for k in ("workspace","screen","xid","tab","number","uid",
                                                   "status","pid","allowed","exit","title")) for r in self.rows]
            if signature != self.signature:
                self.signature = signature
                self.populate()
            self.tail()
        except Exception as exc:
            self.rows = []
            self.signature = None
            self.populate()
            self.error(exc)
        return True

    def populate(self):
        self.rebuilding = True
        self.model.clear()
        self.paths = {}
        def append(parent, name, uid):
            it = self.model.append(parent, (name, uid))
            self.paths[uid] = self.model.get_path(it)
            return it
        for i in range(1,10):
            group = [r for r in self.rows if r["workspace"] == i]
            panes = sum(bool(r["tab"]) for r in group)
            top = append(None, f"W{i}   ·   " + (f"{panes} pane" + ("s" if panes != 1 else "") if panes else "Apps" if group else "Empty"), f"w{i}")
            last = page = None
            for r in group:
                if last != r["xid"]:
                    last, page = r["xid"], None
                    name = "Terminator" if r["tab"] else r["title"]
                    window = append(top, f"{r['window']}   {name}  ·  S{r['screen']}", "x"+str(last) if r["tab"] else r["uid"])
                if r["tab"]:
                    if page != r["tab"]:
                        page = r["tab"]
                        tab = append(window, f"Tab {page}", f"t{last}-{page}")
                    append(tab, f"Pane {r['number']}   ·   {describe(r)}", r["uid"])
        self.tree.expand_all()
        self.counts.set_text(f"    {sum(bool(r['tab']) for r in self.rows)} PANES")
        self.rebuilding = False
        if self.selected is None and self.rows:
            self.selected = self.rows[0]["uid"]
        if self.selected not in self.paths:
            self.entry.set_text("")
            self.selected = "w1"
            self.watch.set_active(False)
        self.choose(self.selected)

    def toggle_routes(self):
        self.all_routes = not self.all_routes
        self.overview.set_label("One" if self.all_routes else "All")
        self.overview.set_tooltip_text("Show selected workspace" if self.all_routes else "Show all workspaces")
        self.changed(self.tree.get_selection())

    def select_graph(self, uid):
        self.choose(uid)
        self.tree.grab_focus()

    def jump(self, i):
        if self.all_routes:
            self.toggle_routes()
        self.choose(f"w{i}")

    def choose(self, uid):
        if uid not in self.paths:
            return
        path = self.paths[uid]
        self.tree.expand_to_path(path)
        self.tree.set_cursor(path)
        self.tree.scroll_to_cell(path, None, False, 0, 0)

    def changed(self, selection):
        model, it = selection.get_selected()
        if self.rebuilding or not it:
            return
        uid = model[it][1]
        if uid != self.selected:
            self.entry.set_text("")
            self.watch.set_active(False)
        self.selected = uid
        w = model.get_path(it).get_indices()[0]+1
        for i,b in enumerate(self.tags,1):
            ctx = b.get_style_context()
            (ctx.add_class if i == w else ctx.remove_class)("active")
        r = self.current()
        self.heading.set_text("ALL ROUTES" if self.all_routes else "LIVE ROUTES")
        self.route.set_text("Select a destination" if not r else r["title"] or "Terminator")
        self.route.set_tooltip_text(self.route.get_text())
        group = self.rows if self.all_routes else [p for p in self.rows if p["workspace"] == w]
        self.flow.update(None if self.all_routes else w, group, uid)
        self.snaps.set_sensitive(any(p["tab"] for p in group))
        self.inspect.set_sensitive(bool(r))
        self.focus.set_sensitive(bool(r))
        self.watch.set_sensitive(bool(r and r["tab"]))
        self.mic.set_sensitive(bool(r and r["tab"]))
        self.target.set_text(f"W{w} · T{r['window']} · Tab {r['tab']} · Pane {r['number']}"
                             if r and r["tab"] else "Select a terminal pane")
        enabled = bool(r and r["allowed"] and r["status"] == "Shell")
        self.entry.set_sensitive(enabled)
        self.send.set_sensitive(enabled)
        self.tip.set_text("Check the prompt is empty before sending." if enabled else
                          "At an empty local prompt, right-click and allow one command." if r and "api" in r else
                          "Use + Terminal for one-command access. Start+C returns from inspection.")
        self.tail()

    def current(self):
        return next((r for r in self.rows if r["uid"] == self.selected), None)

    def tail(self, *_):
        r = self.current()
        text = ""
        if self.watch.get_active() and r and r["tab"]:
            try:
                text = live.preview(r)
            except Exception:
                text = "Preview unavailable"
        self.output.get_buffer().set_text(text)

    def go(self, full):
        r = self.current()
        if not r:
            return False
        try:
            fresh = next((p for p in live.snapshot() if p["uid"] == r["uid"] and p["xid"] == r["xid"]), None)
            if not fresh:
                raise RuntimeError("Pane changed. Refresh and select it again.")
            live.visit(fresh, self.win.get_window().get_xid(), full)
            if full:
                self.visiting = fresh
            self.info.set_text("Returned to the workspace tree." if full else "Focused selected window.")
        except Exception as exc:
            self.error(exc)
        return False

    def review(self):
        r, text = self.current(), self.entry.get_text()
        if not r or not text.strip():
            return
        dialog = Gtk.MessageDialog(transient_for=self.win, modal=True, text="Run at an empty shell prompt?")
        dialog.format_secondary_text(self.target.get_text()+"\n\n"+text)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Send command", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        ok = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        if ok:
            try:
                if not self.current() or any(self.current()[k] != r[k] for k in
                        ("uid", "xid", "tab", "number", "workspace", "window", "pid")):
                    raise RuntimeError("Target changed. Review again.")
                live.action(r, "send", text)
                self.entry.set_text("")
                self.info.set_text("Delivered to Terminator. Check preview for the result.")
                self.refresh()
            except Exception as exc:
                self.error(exc)


if __name__ == "__main__":
    sys.exit(Center().run(sys.argv))
