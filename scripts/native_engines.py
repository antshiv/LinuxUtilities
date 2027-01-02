"""GTK adapter for optional prebuilt CKE workers. Discovery never executes a model."""

import json
import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parents[1] / "linuxutilities"
if not LAUNCHER.exists() and LAUNCHER.parent == Path("/usr/lib/cke-voice"):
    LAUNCHER = Path("/usr/lib/linuxutilities/linuxutilities")
FILTER = "Native ASR"
PORT = "18086"


def command(*args):
    launcher = [LAUNCHER, "asr"] if LAUNCHER.exists() else ["/bin/bash", Path(__file__).with_name("asr_worker.sh")]
    result = subprocess.run(
        [*launcher, *args], capture_output=True, text=True, errors="replace",
        timeout=10 if args[0] in ("list", "status") else 300,
    )
    if result.returncode:
        message = result.stderr.strip() or "Worker command failed"
        raise RuntimeError(" ".join(message.split())[:220])
    return result.stdout


@dataclass(frozen=True)
class Package:
    name: str
    path: str
    title: str
    detail: str
    usable: bool = True


def describe(name, path):
    try:
        release = Path(path)
        if not release.is_absolute() or not os.access(release / "worker", os.X_OK):
            raise ValueError
        manifest = json.loads((release / "manifest.json").read_text())
        http = manifest["http"]
        if (manifest["schema"] != "cke.native.worker.v1" or http["loopback"] is not True
                or http["post"] != "/v1/audio/transcriptions"):
            raise ValueError
        family = http.get("family")
        if not family and manifest.get("circuit") == "whisper_audio_frontend":
            family = "whisper"
        if not family:
            raise ValueError
        title = {
            "cohere_asr_v2": "Cohere 2", "tinyasr": "TinyASR Zipformer",
            "whisper": "Whisper", "parakeet": "Parakeet TDT",
        }.get(family, str(family).replace("_", " ").title())
        formats = ", ".join({"audio/mpeg": "MP3"}.get(t, t.removeprefix("audio/").upper())
                            for t in http.get("input_types", [http.get("media", "audio/wav")]))
        languages = ", ".join(http.get("languages", []))
        detail = "  ·  ".join(filter(None, (formats, languages, http.get("native_backend", ""))))
        return Package(name, path, f"{title}  ·  {name}", detail[:120])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return Package(name, path, name, "Missing release or incompatible manifest", False)


def discover():
    packages = []
    for row in command("list").splitlines():
        name, sep, path = row.partition("\t")
        if sep and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", name):
            packages.append(describe(name, path))
    if not packages:
        return packages, "", ""
    try:
        report = command("status")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        # File verification remains available without a systemd user session.
        return packages, None, ""
    status = dict(line.split("=", 1) for line in report.splitlines() if "=" in line)
    if status.get("ActiveState") == "inactive":
        return packages, "", ""
    if status.get("ActiveState") != "active" or not status.get("WorkingDirectory"):
        return packages, None, ""
    return packages, status["WorkingDirectory"], status.get("MainPID", "")


class Workers:
    def __init__(self, Gtk, GLib, root, results, message, label, button):
        self.Gtk, self.GLib = Gtk, GLib
        self.root, self.results, self.message = root, results, message
        self.label, self.button = label, button
        self.rows = {}
        self.active = ""
        self.busy = self.closed = False
        self.notice = ""
        self.timer = GLib.timeout_add_seconds(10, self.poll)
        root.connect("destroy", self.close)

    def close(self, *_):
        self.closed = True
        self.GLib.source_remove(self.timer)

    def poll(self):
        if self.root.get_mapped() and self.rows:
            self.refresh()
        return True

    def refresh(self, operation="", name=""):
        if self.closed:
            return
        if self.busy:
            if operation:
                self.message.set_text("Native ASR  ·  Refresh in progress. Retry in a moment.")
            return
        self.busy = True
        if operation:
            self.notice = ""
            self.message.set_text(f"Native ASR  ·  {operation.title()} in progress  ·  {name}")
            for line in self.rows.values():
                line.set_sensitive(False)

        def work():
            notice = ""
            if operation:
                try:
                    args = [operation, name]
                    if operation == "start":
                        args.append(PORT)
                    if operation == "install":
                        from worker_release import provision
                        name_installed = provision(name)
                    else:
                        command(*args)
                        if operation=="stop":
                            from engine_deploy import preference, save
                            route = preference()
                            if route.get("name")==name and not route["node"]:
                                save({})
                        name_installed = name
                    notice = {"install": "Installed", "start": "Started", "stop": "Stopped", "verify": "Verification passed"}[operation] + "  ·  " + name_installed
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                    notice = f"{operation.title()} failed for {name}  ·  {exc}"
            try:
                state = discover()
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                self.GLib.idle_add(self.show, None, f"Refresh failed  ·  {exc}")
            else:
                self.GLib.idle_add(self.show, state, notice)

        threading.Thread(target=work, daemon=True).start()

    def show(self, state, notice):
        self.busy = False
        if self.closed:
            return False
        if state is None:
            self.message.set_text("Native ASR  ·  " + notice)
            self.message.show()
            for line in self.rows.values():
                line.state.set_text("Unknown")
                line.state.get_style_context().remove_class("active")
                line.set_sensitive(False)
            return False
        packages, active, pid = state
        if notice or active != self.active:
            self.notice = notice
        self.active = active
        if packages != [line.package for line in self.rows.values()]:
            for line in self.rows.values():
                self.results.remove(line)
            self.rows.clear()
            for package in packages:
                self.add(package)
        summary = f"{len(packages)} registered"
        if active is None:
            summary += "  ·  Service status unavailable. Check systemctl --user and refresh."
        elif active:
            running = next((p.name for p in packages if p.path == active), "another package")
            summary += f"  ·  Running {running}  ·  PID {pid}"
        else:
            summary += f"  ·  Start on 127.0.0.1:{PORT}"
        self.message.set_text("  ·  ".join(filter(None, (FILTER, summary, self.notice))))
        self.message.set_visible(bool(packages or notice))
        for line in self.rows.values():
            p = line.package
            line.set_sensitive(True)
            live = p.path == active
            line.state.set_text("Running" if live else "Installed" if p.usable else "Unavailable")
            line.state.get_style_context().remove_class("active")
            if live:
                line.state.get_style_context().add_class("active")
            line.verify.set_sensitive(p.usable)
            line.toggle.set_label("Stop" if live else "Start")
            line.toggle.set_sensitive(live or (p.usable and active == ""))
            line.toggle.set_tooltip_text(
                "Service status unavailable" if active is None else
                f"Stop {p.name}" if live else "Stop the running worker first" if active
                else f"Start {p.name} on 127.0.0.1:{PORT}"
            )
        self.results.invalidate_filter()
        if hasattr(self.root, "workers_changed"):
            self.root.workers_changed()
        return False

    def add(self, package):
        Gtk = self.Gtk
        line = Gtk.ListBoxRow()
        line.package = package
        bar = Gtk.Box(spacing=8, margin=6)
        line.add(bar)
        group = self.label(bar, FILTER, "accent", False)
        group.set_size_request(110, -1)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        bar.pack_start(text, True, True, 0)
        self.label(text, package.title, "ready", False)
        self.label(text, package.detail, expand=False)
        line.state = self.label(bar, "Installed", "badge", False)
        line.state.set_valign(Gtk.Align.CENTER)
        line.state.set_size_request(115, -1)
        line.verify = self.button(bar, "Verify", lambda: self.refresh("verify", package.name))
        line.verify.set_tooltip_text("Check all files and run the native worker’s self-test")
        line.toggle = self.button(
            bar, "Start", lambda: self.refresh("stop" if self.active == package.path else "start", package.name)
        )
        line.toggle.set_size_request(125, -1)
        line.toggle.get_style_context().add_class("primary")
        self.results.insert(line, len(self.rows))
        self.rows[package.name] = line
        line.show_all()
