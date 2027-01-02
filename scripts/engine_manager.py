"""Local CKE model inventory, verified rebuilds and a repeatable CPU benchmark."""

import contextlib
import fcntl
import json
import os
import subprocess as sp
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import cke_source
import compute_probe
import model_catalog as catalog
import model_runner
import voice_models
import voice_speech

HOME = voice_models.HOME
CKE = HOME / "cke"
ROOT = Path(__file__).resolve().parents[1]
CATALOG = {"whisper": "Whisper Base", **voice_models.NAMES, "kokoro": "Kokoro TTS"}
SAMPLE = CKE / "version/v8/test_assets/parakeet_tdt_0_6b_v3/2086-149220-0033.wav"


def read(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def built_revision():
    try:
        return (HOME / "ready").read_text().strip()
    except OSError:
        return ""


def installed(key):
    if key == "kokoro":
        return voice_speech.tts_ready()
    if key != "whisper":
        return voice_models.ready(key)
    return (
        bool(built_revision())
        and (CKE / ".venv/bin/python").is_file()
        and all(
            (HOME / "run" / role / file).is_file()
            for role in ("encoder", "decoder")
            for file in ("libmodel.so", "libckernel_engine.so", "weights.bump")
        )
    )


def inventory():
    try:
        source = cke_source.revision(CKE)
    except (OSError, sp.SubprocessError):
        source = ""
    result = {}
    for key in CATALOG:
        valid = installed(key)
        path = HOME / ({"whisper": "run", "kokoro": "built"}.get(key, "engines/" + key))
        status = (
            "Compiled" if valid else "Needs repair" if path.exists() else "Available"
        )
        reason = ""
        if key in voice_models.NAMES:
            try:
                voice_models.preflight(key)
            except (OSError, ValueError) as exc:
                reason = str(exc)
                status = "Unsupported CPU / dependencies"
        if key == "whisper" and valid:
            status = "Encoder + decoder compiled"
            metadata = (
                HOME
                / "models/openai--whisper-base/.cache/huggingface/download/model.safetensors.metadata"
            )
            if metadata.exists() and metadata.read_text().splitlines()[:1] != [
                cke_source.WHISPER
            ]:
                status = "Weight update available"
        result[key] = (status, reason)
    try:
        gpu = sp.check_output(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            text=True,
            timeout=3,
            stderr=sp.DEVNULL,
        ).strip()
    except (OSError, sp.SubprocessError):
        gpu = ""
    notes = Path.home() / "VoiceNotes"
    try:
        latest = max(
            notes.glob("*/asr.json"), key=lambda f: f.stat().st_mtime, default=None
        )
    except OSError:
        latest = None
    host = catalog.resources(HOME)
    capabilities = {}
    for key, model in catalog.MODELS.items():
        ready = installed(key) if key in CATALOG else model_runner.verified(key)
        fit, hint = catalog.assess(key, host, not ready)
        state = (
            result[key][0] if key in result else "Verified" if ready else "Available"
        )
        if (
            key == "kokoro"
            and ready
            and compute_probe.get(8111, "/health").get("ready") is True
        ):
            state = "Service ready"
        capabilities[key] = dict(
            **vars(model),
            installed=ready,
            requires_torch_build=key in cke_source.TORCH_BUILDS,
            fit=fit,
            hint=hint,
            state=fit if fit != "Ready" else state,
        )
    return {
        "host": host,
        "capabilities": capabilities,
        "source": source,
        "build": built_revision(),
        "pin": cke_source.REVISION,
        "gpu": gpu,
        "models": result,
        "last": read(latest) if latest else {},
        "benchmark": read(HOME / "benchmark.json"),
    }


def benchmark():
    import voice_agent

    if not installed("whisper"):
        raise ValueError("Install Whisper Base first")
    with wave.open(str(SAMPLE)) as audio:
        duration = audio.getnframes() / audio.getframerate()
    with tempfile.TemporaryDirectory() as tmp:
        start = time.monotonic()
        text = voice_agent.transcribe(
            SAMPLE,
            Path(tmp) / "report.json",
            CKE,
            voice_agent.DEFAULT_MODEL,
            HOME / "run",
            verbatim=True,
        )
        elapsed = time.monotonic() - start
    if not text.strip() or duration <= 0:
        raise ValueError("No speech decoded")
    data = {
        "seconds": elapsed,
        "audio": duration,
        "rtf": elapsed / duration,
        "revision": built_revision(),
        "date": time.strftime("%Y-%m-%d %H:%M"),
    }
    with tempfile.NamedTemporaryFile("w", dir=HOME, delete=False) as out:
        json.dump(data, out)
    Path(out.name).replace(HOME / "benchmark.json")
    return data


def activate(stage, paths):
    # Keep a rollback copy until every verified component has been promoted.
    backup = Path(tempfile.mkdtemp(dir=HOME, prefix=".previous-"))
    changed = []
    try:
        for rel in paths:
            old, new = HOME / rel, stage / rel
            old.parent.mkdir(parents=True, exist_ok=True)
            saved = backup / rel
            saved.parent.mkdir(parents=True, exist_ok=True)
            if old.exists():
                old.rename(saved)
            changed.append((old, new, saved))
            new.rename(old)
    except BaseException:
        for old, new, saved in reversed(changed):
            if old.exists():
                old.rename(new)
            if saved.exists():
                saved.rename(old)
        raise
    print("Previous files retained in", backup)


def update(key, build_tools=False):
    cke_source.require_build_tools(key, build_tools)
    voice = [sys.executable, str(ROOT / "voice"), "setup"]
    if build_tools:
        voice.append("--build-tools")
    bundle = HOME / {"whisper": "run", "kokoro": "built"}.get(key, "engines/" + key)
    if not (CKE / ".venv/bin/python").exists() or not bundle.exists():
        sp.run(
            [*voice, *(["--tts"] if key == "kokoro" else ["--model", key])], check=True
        )
        return
    if cke_source.revision(CKE) != cke_source.REVISION:
        raise ValueError(
            "Installed CKE differs from the pinned source. Existing runtime preserved."
        )
    with (
        (HOME / ".setup.lock").open("a") as lock,
        tempfile.TemporaryDirectory(dir=HOME) as tmp,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stage = Path(tmp)
        # Compile against isolated sources and dependencies, never the running venv.
        cke_source.checkout(stage / "cke")
        env = dict(
            os.environ, VOICE_HOME=tmp, VOICE_WHISPER_REVISION=cke_source.WHISPER
        )
        if key == "kokoro":
            sp.run(
                [
                    sys.executable,
                    "-c",
                    "import voice_speech; voice_speech.prepare_tts(build_tools=True)",
                ],
                cwd=ROOT / "scripts",
                env=env,
                check=True,
            )
            paths = ["kokoro", "built", "tts"]
        else:
            sp.run([*voice, "--model", key], env=env, check=True)
            paths = (
                ["models/openai--whisper-base", "run", "check.json", "ready"]
                if key == "whisper"
                else ["models/" + key, "engines/" + key]
            )
        activate(stage, paths)


def panel(Gtk, GLib, win, terminal):
    import native_engines

    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, margin=8)

    def row(style="node"):
        bar = Gtk.Box(spacing=12)
        bar.get_style_context().add_class(style)
        root.add(bar)
        return bar

    def label(parent, text, style="meta", expand=True):
        w = Gtk.Label(
            label=text, xalign=0, wrap=True, max_width_chars=78, selectable=True
        )
        w.get_style_context().add_class(style)
        parent.pack_start(w, expand, expand, 0)
        return w

    def button(parent, title, cb):
        b = Gtk.Button(label=title)
        b.set_valign(Gtk.Align.CENTER)
        b.connect("clicked", lambda *_: cb())
        parent.add(b)
        return b

    items = {}
    current = {}
    running = False
    job = None

    def action(key, rebuild=False):
        nonlocal job
        if key not in current:
            return
        if job and job.poll() is None:
            status.set_text(
                "Finish the current model task and close its terminal first."
            )
            return
        item = current[key]
        details = item["fit"] in ("Preview", "Blocked")
        local_build = (rebuild or not item["installed"]) and item["requires_torch_build"]
        if details or rebuild or not item["installed"] or item["fit"] == "Caution":
            message = item["task"] + "\n\n"
            if not details and (rebuild or not item["installed"]):
                message += "Download dependencies and weights, prepare locally and verify with a sample. Finish active dictation first.\n"
                if local_build:
                    message += (
                        "This local build downloads CPU PyTorch and conversion tools. "
                        "Cancel to skip this build. Prepared speech workers appear under Native ASR.\n"
                    )
                if key == "kokoro" and not installed("whisper"):
                    message += "Initial voice setup also installs Whisper Base.\n"
            if item["ram"]:
                message += f"Suggested budget · {item['ram']} GiB RAM · {item['disk']} GiB setup space\n"
            dlg = Gtk.MessageDialog(
                transient_for=win,
                modal=True,
                buttons=Gtk.ButtonsType.CLOSE if details else Gtk.ButtonsType.OK_CANCEL,
                text=item["name"],
            )
            if local_build and not details:
                dlg.get_widget_for_response(Gtk.ResponseType.OK).set_label("Build with PyTorch")
                dlg.set_default_response(Gtk.ResponseType.CANCEL)
            dlg.format_secondary_text(message + item["hint"])
            ok = dlg.run() == Gtk.ResponseType.OK
            dlg.destroy()
            if details or not ok:
                return
        try:
            job = terminal(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "update" if rebuild else "run",
                    key,
                    *(["--build-tools"] if local_build else []),
                ]
            )
        except OSError as e:
            status.set_text(str(e))
            return

        def check():
            if not root.get_mapped():
                return False
            if job.poll() is None:
                return True
            refresh(False)
            return False

        GLib.timeout_add_seconds(1, check)
        status.set_text(
            "Opened "
            + item["name"]
            + " in a terminal. Close it after the run to refresh."
        )

    title = row("quick")
    label(title, "AI Engine Manager", "title")
    bench = button(title, "Benchmark Whisper", lambda: refresh(True))
    bench.get_style_context().add_class("primary")
    bench.set_sensitive(False)
    status = label(root, "Reading engine status…", "accent", False)
    device = label(root, "", expand=False)
    info = label(root, "", expand=False)
    controls = row("quick")
    groups = Gtk.ComboBoxText()
    groups.append_text("All capabilities")
    for name in dict.fromkeys(m.group for m in catalog.MODELS.values()):
        groups.append_text(name)
    groups.append_text(native_engines.FILTER)
    groups.set_active(0)
    controls.add(groups)
    search = Gtk.SearchEntry(placeholder_text="Search models or tasks · Enter to open")
    controls.pack_start(search, True, True, 0)
    runnable = Gtk.CheckButton(label="Runnable only")
    controls.add(runnable)
    native_note = label(root, "", "accent", False)
    native_note.set_no_show_all(True)
    results = Gtk.ListBox()
    workers = native_engines.Workers(Gtk, GLib, root, results, native_note, label, button)
    results.set_name("capabilities")
    results.set_activate_on_single_click(False)
    results.set_placeholder(Gtk.Label(label="No matching models"))
    scroll.add(results)
    root.pack_start(scroll, True, True, 0)
    priority = ["whisper", "kokoro", "indra", "qwen", "tabpfn", "digest", "embedding"]
    for key in dict.fromkeys(priority + list(catalog.MODELS)):
        model = catalog.MODELS[key]
        line = Gtk.ListBoxRow()
        line.key = key
        bar = Gtk.Box(spacing=8, margin=6)
        line.add(bar)
        results.add(line)
        group = label(bar, model.group, "accent", False)
        group.set_size_request(110, -1)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        bar.pack_start(text, True, True, 0)
        label(text, model.name, "ready", False)
        label(text, model.task, expand=False)
        desc = label(bar, "…", "meta", False)
        desc.set_size_request(115, -1)
        rebuild = button(bar, "↻", lambda k=key: action(k, True))
        rebuild.set_tooltip_text("Update weights and rebuild")
        rebuild.set_no_show_all(True)
        btn = button(bar, "Checking", lambda k=key: action(k))
        btn.set_size_request(125, -1)
        btn.set_sensitive(False)
        if model.runner:
            btn.get_style_context().add_class("primary")
        items[key] = (desc, btn, rebuild, line)

    def visible(line):
        if hasattr(line, "package"):
            p = line.package
            return (
                (not groups.get_active() or groups.get_active_text() in ("ASR", native_engines.FILTER))
                and search.get_text().strip().casefold() in f"Native ASR {p.title} {p.detail}".casefold()
                and (not runnable.get_active() or p.usable)
            )
        m = catalog.MODELS[line.key]
        return (
            (not groups.get_active() or groups.get_active_text() == m.group)
            and search.get_text().strip().casefold()
            in f"{m.group} {m.name} {m.task}".casefold()
            and (
                not runnable.get_active()
                or current.get(line.key, {}).get("fit") in ("Ready", "Caution")
            )
        )

    results.set_filter_func(visible)
    for w, event in (
        (search, "search-changed"),
        (groups, "changed"),
        (runnable, "toggled"),
    ):
        w.connect(event, lambda *_: results.invalidate_filter())

    def activate(line):
        if hasattr(line, "package"):
            if line.verify.is_sensitive():
                line.verify.clicked()
        else:
            action(line.key)

    results.connect("row-activated", lambda _, line: activate(line))

    def first(*_):
        for line in results.get_children():
            if visible(line):
                activate(line)
                break

    search.connect("activate", first)
    label(
        root,
        "Enter verifies native ASR packages or opens catalog items. Super + V opens dictation.",
        expand=False,
    )

    def show(data, error):
        nonlocal running
        running = False
        if not data:
            if not current:
                for desc, btn, _, _ in items.values():
                    desc.set_text("Unavailable")
                    btn.set_label("Check failed")
            status.set_text(error)
            return False
        status.set_text(
            "CKE   "
            + (data["source"][:10] or "not installed")
            + "    /    Release pin   "
            + data["pin"][:10]
            + "    /    Whisper build   "
            + (data["build"][:10] or "none")
        )
        device.set_text(
            "Local CPU  ·  {threads} threads    /    RAM  {available:.1f} of {ram:.1f} GiB available    /    Disk  {disk:.0f} GiB free    /    GPU  ·  ".format(
                **data["host"]
            )
            + (data["gpu"] or "No NVIDIA GPU detected")
        )
        last = data["last"]
        note = (
            "Last dictation   ·   "
            + str(last.get("model", "No recording"))
            + "   ·   "
            + str(
                last.get(
                    "execution",
                    "Local CPU"
                    if last.get("model") == "Whisper Base" and last.get("live") is False
                    else "Location unrecorded",
                )
            )
        )
        if isinstance(last.get("finish_seconds"), (int, float)):
            note += f"   ·   {last['finish_seconds']:.2f}s to finish"
        b = data["benchmark"]
        line = "Run the bundled speech sample to measure end-to-end decoding time."
        if b.get("revision") == data["build"] and all(
            isinstance(b.get(k), (float, int)) for k in ("seconds", "audio", "rtf")
        ):
            line = f"CPU benchmark   ·   {b['seconds']:.2f}s for {b['audio']:.2f}s audio   ·   RTF {b['rtf']:.3f}   ·   {b.get('date', '')}"
        info.set_text(note + "\n" + (error or line))
        current.update(data["capabilities"])
        bench.set_sensitive(current["whisper"]["installed"])
        for key, item in current.items():
            desc, btn, rebuild, line = items[key]
            details = item["fit"] in ("Blocked", "Preview")
            for style in ("err", "active", "badge"):
                desc.get_style_context().remove_class(style)
            if item["fit"] in ("Blocked", "Caution"):
                desc.get_style_context().add_class("err")
            elif item["installed"]:
                desc.get_style_context().add_class("badge")
                desc.get_style_context().add_class("active")
            desc.set_valign(Gtk.Align.CENTER)
            desc.set_text(
                item["state"].replace("Encoder + decoder compiled", "Compiled")
            )
            btn.set_label(
                "Details"
                if details
                else "Run"
                if item["installed"]
                else "Local build…"
                if item["requires_torch_build"]
                else "Install & run"
            )
            btn.set_sensitive(True)
            rebuild.set_visible(item["installed"] and key in CATALOG and not details)
            hint = item["hint"]
            if item["ram"]:
                hint += f" Suggested RAM {item['ram']} GiB · setup space {item['disk']} GiB."
            line.set_tooltip_text(hint.strip())
        results.invalidate_filter()
        return False

    def refresh(run):
        nonlocal running
        if running:
            return
        running = True
        status.set_text(
            "Benchmarking local Whisper…" if run else "Checking local engine…"
        )

        def worker():
            error = ""
            if run:
                try:
                    benchmark()
                except (
                    OSError,
                    RuntimeError,
                    ValueError,
                    sp.SubprocessError,
                    wave.Error,
                    EOFError,
                ) as e:
                    error = str(e)
            try:
                GLib.idle_add(show, inventory(), error)
            except (
                OSError,
                RuntimeError,
                ValueError,
                sp.SubprocessError,
                wave.Error,
                EOFError,
            ) as e:
                GLib.idle_add(show, None, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def refresh_all(*_):
        workers.refresh()
        refresh(False)

    root.refresh_models = refresh_all
    root.connect("map", refresh_all)
    return root


def execute(key, rebuild=False, build_tools=False):
    model = catalog.MODELS[key]
    ready = installed(key) if key in CATALOG else model_runner.verified(key)
    fit, hint = catalog.assess(key, catalog.resources(HOME), rebuild or not ready)
    if fit in ("Preview", "Blocked"):
        raise ValueError(hint)
    if fit == "Caution":
        print(hint)
        if not sys.stdin.isatty() or input("Continue? [y/N] ").lower() != "y":
            return
    if key in CATALOG:
        if rebuild or not ready:
            update(key, build_tools)
        if key == "whisper":
            print(json.dumps(benchmark(), indent=2))
        elif key == "kokoro":
            import voice_kokoro

            with contextlib.ExitStack() as stack:
                if not compute_probe.get(8111, "/health"):
                    try:
                        sp.run(
                            ["systemctl", "--user", "start", "cke-kokoro.service"],
                            check=True,
                        )
                    except (OSError, sp.CalledProcessError):
                        server = stack.enter_context(
                            sp.Popen([sys.executable, voice_kokoro.__file__, "serve"])
                        )
                        stack.callback(server.terminate)
                voice_kokoro.check()
                if sys.stdin.isatty():
                    text = input(
                        "Type a sentence to hear it or Enter to finish › "
                    ).strip()
                    if text:
                        voice_speech.speak(None, 8111, text, None)
        else:
            print(voice_models.decode(SAMPLE, key)[1]["transcript_text"])
    else:
        path = prompt = None
        if ready and sys.stdin.isatty():
            if key in ("indra", "tabpfn"):
                if key == "tabpfn":
                    print("Use the format in", model_runner.BASE / "tabpfn/example.txt")
                value = input("Local file path or Enter for the sample › ").strip()
                if value:
                    path = Path(value).expanduser().resolve(strict=True)
                    if not path.is_file():
                        raise ValueError("Select a file")
            elif key in ("qwen", "digest"):
                prompt = input("Short text or Enter for the sample › ").strip()
                if len(prompt.encode()) > 800:
                    raise ValueError("Use at most 800 bytes of text.")
        model_runner.run(key, path, prompt, build_tools)
    print(model.name, "· local run complete.")


if __name__ == "__main__":
    if sys.argv[1:] == ["benchmark"]:
        print(json.dumps(benchmark(), indent=2))
    elif len(sys.argv) >= 3 and sys.argv[1] in ("run", "update"):
        code = 0
        try:
            if sys.argv[2] not in catalog.MODELS:
                raise ValueError("Unknown model")
            if sys.argv[3:] not in ([], ["--build-tools"]):
                raise ValueError("Expected MODEL [--build-tools]")
            execute(sys.argv[2], sys.argv[1] == "update", bool(sys.argv[3:]))
        except (OSError, RuntimeError, ValueError, sp.SubprocessError) as exc:
            print("Model operation failed.", exc)
            code = 1
        if sys.stdin.isatty():
            input("Press Enter to close.")
        sys.exit(code)
    else:
        print(json.dumps(inventory(), indent=2))
