"""Terminator layout snapshots. Never capture keystrokes, terminal contents or commands."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from gi.repository import GLib, Gtk
from terminatorlib import plugin
from terminatorlib.terminator import Terminator

AVAILABLE = ["LinuxUtilitiesLayout"]
ROOT = Path(os.environ.get("XDG_STATE_HOME", Path.home()/".local/state"))/"linuxutilities/terminal-layouts"
KEYS = {"type","parent","order","size","ratio","directory","active_page"}
TYPES = {"Window","Terminal","Notebook","HPaned","VPaned"}


def awesome(script):
    return subprocess.run(["awesome-client",script],text=True,capture_output=True,timeout=2,check=True).stdout


def capture(app):
    layout = {}
    for key, obj in app.describe_layout(save_cwd=True).items():
        if obj["type"] not in TYPES:
            raise ValueError("Unknown Terminator layout type")
        layout[key] = {k:v for k,v in obj.items() if k in KEYS}
    if not any(obj["type"] == "Terminal" for obj in layout.values()):
        raise ValueError("No terminals")
    positions = {}
    try:
        mapping = awesome("""local out={} for _,c in ipairs(client.get()) do
            if c.first_tag then table.insert(out,c.window..":"..c.screen.index..":"..c.first_tag.index) end
            end return table.concat(out,",")""")
        positions = {int(x):[int(s),int(t)] for x,s,t in re.findall(r"(\d+):(\d+):(\d+)",mapping)}
    except (OSError,subprocess.SubprocessError):
        pass
    tags = [positions.get(w.get_window().get_xid()) for w in app.windows]
    return {"layout":layout,"tags":tags}


def write_snapshot(data, manual=False):
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    name="pinned" if manual else f"auto-{time.time_ns()}"
    with tempfile.NamedTemporaryFile(mode="w",dir=ROOT,delete=False) as f:
        json.dump(data,f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,ROOT/(name+".json"))
    if not manual:
        for path in sorted(ROOT.glob("auto-*.json"))[:-20]:
            path.unlink(missing_ok=True)


def reposition(windows,tags):
    script=[]
    for window,tag in zip(windows,tags):
        if not tag or not window.get_window():
            continue
        screen,number=map(int,tag)
        xid=int(window.get_window().get_xid())
        script.append(f"""for _,c in ipairs(client.get()) do if c.window=={xid} then
          local s=screen[{screen}] or screen.primary or screen[1]
          if s.tags[{number}] then c:move_to_tag(s.tags[{number}]) end
          end end""")
    if script:
        try:
            awesome("\n".join(script))
        except (OSError,subprocess.SubprocessError):
            pass
    return False


def restore(app,data):
    tree={}
    for name,obj in data["layout"].items():
        if obj["type"] not in TYPES or (obj["type"]!="Window" and obj["parent"] not in tree):
            raise ValueError("Invalid layout")
        row={k:v for k,v in obj.items() if k in KEYS}
        if "directory" in row and not os.path.isdir(row["directory"]):
            row.pop("directory")
        tree[name]=row
    before=list(app.windows)
    original=app.layoutname
    name="LinuxUtilities-"+str(time.time_ns())
    app.config.add_layout(name,tree)
    try:
        app.create_layout(name)
        app.layout_done()
    finally:
        app.config.del_layout(name)
        app.layoutname=original
        app.doing_layout=False
    windows=[w for w in app.windows if w not in before]
    GLib.timeout_add(600,reposition,windows,data["tags"])


class LinuxUtilitiesLayout(plugin.MenuItem):
    capabilities=["terminal_menu"]

    def __init__(self):
        super().__init__()
        self.last=None
        self.timer=GLib.timeout_add_seconds(30,self.snapshot)

    def unload(self):
        GLib.source_remove(self.timer)

    def snapshot(self):
        app=Terminator()
        if app.windows and not app.doing_layout:
            try:
                data=capture(app)
                if data!=self.last:
                    write_snapshot(data)
                    self.last=data
            except Exception as exc:
                print("Layout snapshot failed:",exc)
        return True

    def action(self,item,path):
        try:
            if path is None:
                write_snapshot(capture(Terminator()),manual=True)
            else:
                restore(Terminator(),json.loads(path.read_text()))
        except Exception as exc:
            dialog=Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,buttons=Gtk.ButtonsType.CLOSE,
                                     text=f"Layout operation failed: {exc}")
            dialog.run()
            dialog.destroy()

    def callback(self,menuitems,menu,terminal):
        root=Gtk.MenuItem.new_with_label("LinuxUtilities · Window layouts")
        sub=Gtk.Menu()
        root.set_submenu(sub)
        menuitems.append(root)
        def add(label,path):
            item=Gtk.MenuItem.new_with_label(label)
            item.connect("activate",self.action,path)
            sub.append(item)
        add("Save current layout",None)
        for path in [ROOT/"pinned.json",*sorted(ROOT.glob("auto-*.json"),reverse=True)]:
            try:
                data=json.loads(path.read_text())
                stamp=time.strftime("%b %d %H:%M:%S",time.localtime(path.stat().st_mtime))
                count=sum(o["type"]=="Terminal" for o in data["layout"].values())
                kind="saved" if path.stem=="pinned" else "automatic"
                add(f"Reopen {kind} · {stamp} · {len(data['tags'])} windows, {count} panes",path)
            except (OSError,ValueError,KeyError):
                continue
        sub.show_all()
