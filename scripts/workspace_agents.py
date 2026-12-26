"""Track local foreground agents separately from confirmed summary replies."""
from pathlib import Path
import subprocess
import time
import sys
import gi
gi.require_version("Gtk","3.0")
from gi.repository import Gtk, GLib
from agent_reply_ledger import completed_summary, load_ledger
from voice_terminator_targets import (discover_terminals, terminal_rows, local_agent_panes,
                                      local_agent_workspace)


def reply_state(record):
    if not record:
        return "No summary", None
    try:
        if completed_summary(record):
            return "Summary ready", record["id"]
    except (OSError, ValueError, KeyError, UnicodeError):
        return "Check reply", None
    if record.get("delivery") == "enter_sent":
        pending = time.time_ns()-record["created_ns"] < 3600*10**9
        return ("Awaiting reply" if pending else "No reply"), None
    return "Unconfirmed", None


def activity(identity):
    ticks = 0
    for pid, start in identity[-1]:
        fields = (Path("/proc")/pid/"stat").read_text().rsplit(")",1)[1].split()
        if fields[19] != start:
            raise ValueError("Process changed")
        ticks += int(fields[11])+int(fields[12])
    return ticks


class Agents:
    def __init__(self, center, bar):
        self.center = center
        self.picker = Gtk.ComboBoxText()
        self.picker.set_hexpand(True)
        self.picker.set_tooltip_text("Foreground agents. Activity measures CPU use. Only verified replies are marked ready.")
        bar.pack_start(self.picker,True,True,0)
        self.picker.get_cells()[0].set_property("ellipsize", 3)
        self.picker.get_cells()[0].set_property("width-chars", 12)
        speak = Gtk.Button(label="Listen")
        speak.set_tooltip_text("Read the current agent status list aloud")
        speak.connect("clicked", lambda *_: self.speak())
        bar.pack_start(speak,False,False,0)
        self.actions = []
        for title,kind in (("Ask for summary","ask"), ("Hear reply","hear")):
            b = Gtk.Button(label=title)
            b.connect("clicked", self.invoke, kind)
            self.actions.append(b)
            bar.pack_start(b,False,False,0)
        self.picker.connect("changed",self.buttons)
        self.ticks, self.items, self.jobs = {}, {}, {}
        self.signature = None
        self.timer = GLib.timeout_add_seconds(4,self.refresh)
        center.win.connect("destroy",lambda *_:GLib.source_remove(self.timer))
        GLib.idle_add(self.first)

    def speak(self):
        self.refresh()
        text = ". ".join(item[0] for item in self.items.values()) or "No local foreground agents detected."
        try:
            subprocess.Popen(["spd-say","--",text])
        except OSError:
            self.center.info.set_text("Speech Dispatcher is unavailable.")

    def first(self):
        self.refresh()
        return False

    def buttons(self, *_):
        uid = self.picker.get_active_id()
        item = self.items.get(uid)
        self.picker.set_tooltip_text(item[0] if item else "No agent selected")
        self.actions[0].set_sensitive(bool(item and item[3] and uid not in self.jobs))
        self.actions[1].set_sensitive(bool(item and item[2] and uid not in self.jobs))

    def refresh(self):
        items, ticks = {}, {}
        try:
            labels = {r[1]:f"{r[2]} · {r[3].split(':')[0]}" for r in terminal_rows(discover_terminals())}
        except Exception:
            labels = {}
        try:
            latest = {r["pane_id"]:r for r in load_ledger()["requests"]}
            routes = {r["uid"]:r for r in self.center.rows}
            for uid in sorted(local_agent_panes()):
                ident = local_agent_workspace(uid, foreground=True, identity=True)
                if not ident:
                    continue
                try:
                    count = activity(ident)
                except (OSError,ValueError,IndexError):
                    continue
                ticks[ident] = count
                busy = count > self.ticks.get(ident,count)
                where = labels.get(uid,"Local pane")
                r = routes.get(uid)
                if r:
                    where = f"W{r['workspace']} · T{r['window']} · Tab {r['tab']} · Pane {r['number']}"
                state, reply = reply_state(latest.get(uid))
                name = f"{ident[3]}  ·  {ident[0].name}  ·  {where}"
                status = "CPU active" if busy else "Connected"
                items[uid] = (f"{name}  /  {status}  /  {state}",ident,reply,uid in labels)
        except (OSError,ValueError,KeyError):
            self.center.info.set_text("Unable to read local agent status.")
        self.ticks, self.items = ticks, items
        signature = [(uid,item[0]) for uid,item in items.items()]
        if signature != self.signature and not self.picker.get_property("popup-shown"):
            selected = self.picker.get_active_id()
            self.picker.remove_all()
            for uid,text in signature:
                self.picker.append(uid,text)
            if not items:
                self.picker.append_text("No foreground agent detected")
            if not selected or not self.picker.set_active_id(selected):
                self.picker.set_active(0)
            self.signature = signature
        for uid,job in list(self.jobs.items()):
            if job.poll() is not None:
                del self.jobs[uid]
                if job.returncode:
                    self.center.info.set_text("Summary or speech unavailable. Check the pane and voice setup before retrying.")
        self.buttons()
        return True

    def invoke(self, _, kind):
        uid = self.picker.get_active_id()
        if uid not in self.items or uid in self.jobs:
            return
        title, identity, reply, reachable = self.items[uid]
        if kind == "ask" and reachable:
            dlg = Gtk.MessageDialog(transient_for=self.center.win, modal=True, text="Send a spoken status request?")
            dlg.format_secondary_text(title+"\n\nThis switches to the agent and submits a request with Enter. Confirm only if the input is empty.")
            dlg.add_button("Cancel",Gtk.ResponseType.CANCEL)
            dlg.add_button("Ask and read aloud",Gtk.ResponseType.OK)
            dlg.set_default_response(Gtk.ResponseType.CANCEL)
            ok = dlg.run() == Gtk.ResponseType.OK
            dlg.destroy()
            if not ok:
                return
            if local_agent_workspace(uid,foreground=True,identity=True) != identity:
                self.center.info.set_text("Agent changed. No request sent.")
                return
            cmd = [Path(__file__).with_name("voice_split.py"),"--record-for",uid,"--summary"]
        elif kind == "hear" and reply:
            cmd = [Path(__file__).with_name("agent_summary_inbox.py"),"--id",reply,"--play"]
        else:
            return
        self.jobs[uid] = subprocess.Popen([sys.executable,*cmd],stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.buttons()
