"""Compute view for the LinuxUtilities Network window."""
import json
import os
from pathlib import Path
import subprocess as sp
import time

from concurrent.futures import ThreadPoolExecutor

import compute_probe


def load_snapshot(data, alias, ssh):
    if alias is None:
        return compute_probe.snapshot()
    command = [*ssh(data, alias), "-T", "-o", "ClearAllForwardings=yes",
               alias, "python3 -I -"]
    probe = Path(compute_probe.__file__).read_bytes()
    result = sp.run(command, input=probe, capture_output=True, timeout=16)
    if result.returncode:
        raise ValueError("Check SSH access and Python 3")
    report = json.loads(result.stdout[:65536])
    if not isinstance(report, dict) or report.get("version") != 1:
        raise ValueError("Unsupported report")
    for key in ("models", "workloads", "gpus"):
        if not isinstance(report.get(key), list) or not all(isinstance(v, str) for v in report[key]):
            raise ValueError("Invalid list")
    if not isinstance(report.get("jobs"), list):
        raise ValueError("Invalid jobs")
    for job in report["jobs"]:
        if not isinstance(job, dict) or not isinstance(job.get("task"), str):
            raise ValueError("Invalid job")
        for field in ("pid", "eta", "step", "total"):
            if field in job and type(job[field]) is not int:
                raise ValueError("Invalid job metric")
    if not all(type(report.get(k)) is int and 0 <= report[k] < 2**62
               for k in ("cpu", "available", "total")) or not 0 <= report["available"] <= report["total"] or not report["total"]:
        raise ValueError("Invalid capacity")
    return report


def job_text(job):
    label = job["task"]
    if job.get("pid"):
        label += f'   ·   PID {job["pid"]}'
    if job.get("total"):
        label += f'   ·   {job.get("step", 0)} / {job["total"]} steps'
    eta = job.get("eta")
    if not eta:
        return label + "   ·   ETA unavailable"
    minutes, seconds = divmod(eta, 60)
    return f"{label}   ·   ~{minutes}m {seconds:02d}s left"


def machine_list(nodes, directory, local):
    """Inventory is display-only. Only explicit profile pins permit SSH."""
    by_ip = {addr: alias for alias, addr in nodes.items()}
    names = {row["ip"]: row["name"] for row in directory}
    rows = [(os.uname().nodename, None, None)]
    for ip in sorted((names.keys() | by_ip.keys()) - local, key=lambda v: tuple(map(int, v.split(".")))):
        rows.append((names.get(ip) or by_ip.get(ip), ip, by_ip.get(ip)))
    return rows


class Dashboard:
    def __init__(self, data, ssh, link, terminal):
        from gi.repository import Gtk, GLib, Gdk, Pango
        self.wrap = Pango.WrapMode.WORD_CHAR
        self.Gtk, self.GLib = Gtk, GLib
        self.data, self.ssh = data, ssh
        self.link, self.terminal = link, terminal
        self.pool = ThreadPoolExecutor(max_workers=5)
        self.busy, self.reports = set(), {}
        self.closed = False
        self.remote_ready = False
        self.rows = []
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.set_name("fleet")
        css = Gtk.CssProvider()
        css.load_from_data(b"""
        #fleet label {font-family: Sans; font-size:14px; color:#c2d2cf}
        #fleet .machine {background:#202b2b; border:1px solid #334744; border-radius:14px; padding:15px 18px}
        #fleet .machine.local {background:linear-gradient(115deg,#183a36,#1d2d34); border-color:#417668}
        #mesh stackswitcher button:checked {background:#8ae5cd;color:#112a27}
        #mesh stackswitcher button:checked label {color:#112a27}
        #fleet label.heading {font-weight:bold;font-size:18px;color:#f4fffa}
        #fleet label.key {color:#90bbb2;font-size:12px;font-weight:bold;letter-spacing:0.6px}
        #fleet label.ok {color:#83ecc5;font-weight:bold}
        #fleet label.warn {color:#ffc585}
        #fleet progressbar trough {min-height:7px;background:#122121;border:none;border-radius:6px}
        #fleet progressbar progress {min-height:7px;background:linear-gradient(90deg,#3ccdb4,#89e2dd);border:none;border-radius:6px}
        #fleet scrolledwindow, #fleet viewport {background:transparent}
        """)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.health = self.label(self.root, "Checking WireGuard hub…" if data.get("hub") else "Local compute", "warn")
        self.summary = self.label(self.root, "Reading this computer…", "ok")
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.root.pack_start(scroll, True, True, 0)
        self.cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_end=10)
        scroll.add(self.cards)
        self.label(self.root, "Manual selection   ·   Local refresh 5s   ·   Linked hosts 30s   ·   ETA uses measured training progress")
        self.inventory([], set())
        self.root.connect("destroy", self.close)
        self.timer = GLib.timeout_add_seconds(5, self.poll)

    def close(self, *_):
        self.closed = True
        self.GLib.source_remove(self.timer)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def label(self, parent, text, style="meta", expand=False):
        w = self.Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=72)
        w.get_style_context().add_class(style)
        parent.pack_start(w, expand, expand, 0)
        return w

    def inventory(self, directory, local):
        rows = machine_list(self.data["nodes"], directory, local)
        if self.rows == rows:
            return
        self.rows = rows
        self.widgets = {}
        Gtk = self.Gtk
        for child in self.cards.get_children():
            child.destroy()
        for title, ip, alias in rows:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
            card.get_style_context().add_class("machine")
            if not ip:
                card.get_style_context().add_class("local")
            self.cards.add(card)
            top = Gtk.Box(spacing=14)
            card.add(top)
            self.label(top, title, "heading")
            self.label(top, ip or "THIS COMPUTER", "key", True)
            if ip and alias is None:
                self.label(top, "Directory only")
                button = Gtk.Button(label="Link SSH")
                button.connect("clicked", lambda _, addr=ip: self.link(addr))
                top.add(button)
                continue
            state = self.label(top, "Checking…", "ok")
            if alias:
                button = Gtk.Button(label="SSH terminal")
                button.connect("clicked", lambda _, host=alias: self.terminal(host))
                top.add(button)
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.add(body)
            self.widgets[alias] = (state, body)
        self.cards.show_all()
        self.reports = {k: v for k, v in self.reports.items() if k in self.widgets}
        for alias in self.widgets:
            if alias in self.reports:
                self.display(alias)
        self.poll()

    def hub_status(self, ready, message):
        self.remote_ready = ready
        self.health.set_text(message)
        ctx = self.health.get_style_context()
        ctx.remove_class("warn" if ready else "ok")
        ctx.add_class("ok" if ready else "warn")
        if not ready:
            for alias, (state, body) in self.widgets.items():
                if alias:
                    self.reports.pop(alias, None)
                    state.set_text("Paused · Waiting for hub SSH")
                    for child in body.get_children():
                        child.destroy()

    def display(self, alias):
        if alias not in self.widgets:
            return
        Gtk = self.Gtk
        report, _, timestamp = self.reports[alias]
        state, body = self.widgets[alias]
        for child in body.get_children():
            child.destroy()
        if report is None:
            state.set_text("Unavailable · Check SSH and Python 3" if alias else "Local metrics unavailable")
            state.get_style_context().add_class("warn")
        else:
            state.get_style_context().remove_class("warn")
            state.set_text(f'{report["cpu"]} CPU threads   ·   {timestamp}')
            state.set_tooltip_text("Last successful check in local time")
            bar = Gtk.Box(spacing=14)
            body.add(bar)
            total, free = report["total"], report["available"]
            self.label(bar, f"{free/2**30:.1f} / {total/2**30:.1f} GiB RAM available")
            meter = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
            meter.set_fraction(min(1.0, free / total))
            meter.set_tooltip_text("Available memory")
            bar.pack_start(meter, True, True, 0)
            grid = Gtk.Grid(row_spacing=7, column_spacing=20)
            body.add(grid)
            lines = [("GPU", "   ·   ".join(report["gpus"]) or "No NVIDIA metrics"),
                     ("WORKLOADS", "   /   ".join(report["workloads"]) or "None detected"),
                     ("LOADED MODELS", "   ·   ".join(report["models"]) or "None reported"),
                     ("RUNNING JOBS", "\n".join(map(job_text, report["jobs"])) or "None detected")]
            for i, (key, value) in enumerate(lines):
                title = Gtk.Label(label=key, xalign=0, valign=Gtk.Align.START)
                title.get_style_context().add_class("key")
                grid.attach(title, 0, i, 1, 1)
                label = Gtk.Label(label=value, xalign=0, wrap=True, hexpand=True, max_width_chars=66)
                label.set_line_wrap_mode(self.wrap)
                label.set_selectable(True)
                grid.attach(label, 1, i, 1, 1)
            body.show_all()
        ready = [self.reports[k][0] for k in self.widgets if k in self.reports and self.reports[k][0]]
        self.summary.set_text(
            f"{len(ready)} reporting   /   {len(self.rows)} devices       "
            f"{sum(len(r['models']) for r in ready)} loaded models       "
            f"{sum(len(r['jobs']) for r in ready)} detected jobs")

    def done(self, alias, report):
        self.busy.discard(alias)
        if not self.closed and alias in self.widgets and (not alias or self.remote_ready):
            self.reports[alias] = (report, time.monotonic(), time.strftime("%H:%M:%S"))
            self.display(alias)

    def check(self, alias):
        try:
            report = load_snapshot(self.data, alias, self.ssh)
        except (OSError, ValueError, sp.SubprocessError, KeyError, TypeError, RecursionError, OverflowError):
            report = None
        self.GLib.idle_add(self.done, alias, report)

    def poll(self, force=False):
        if not force and not self.root.get_mapped():
            return True
        for alias in self.widgets:
            if alias and not self.remote_ready:
                continue
            if alias in self.busy:
                continue
            if alias and not force and alias in self.reports and time.monotonic()-self.reports[alias][1] < 29:
                continue
            self.busy.add(alias)
            self.pool.submit(self.check, alias)
        return True
