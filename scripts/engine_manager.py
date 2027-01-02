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
import worker_release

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


def prepared_whisper():
    """Match the verified runtime already selected by voice_note on older installs."""
    if HOME != Path.home() / ".local/share/linuxutilities/voice":
        return None
    active = (Path.home() / ".local/share/voice-cke/current").resolve()
    if (
        len(active.name) == 40
        and read(active / "verified.json").get("revision") == active.name
        and (active / ".venv/bin/python").is_file()
        and (active / "version/v8/scripts/run_whisper_v8.py").is_file()
        and all(
            (active / role / file).is_file()
            for role in ("encoder", "decoder")
            for file in ("libmodel.so", "libckernel_engine.so", "weights.bump")
        )
    ):
        return active
    return None


def installed(key):
    if key == "kokoro":
        return voice_speech.tts_ready()
    if key != "whisper":
        return voice_models.ready(key)
    return bool(prepared_whisper()) or (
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
        status = "Ready" if valid else "Unavailable"
        reason = ""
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
        ready = key in CATALOG and installed(key)
        # Source recipes are developer tools and cannot make a desktop action runnable.
        usable = ready and key in CATALOG
        try:
            available = not usable and worker_release.release(key) is not None
        except (OSError, ValueError):
            available = False
        setup = key in ("tiny", "qwen", "digest", "embedding", "indra")
        fit = (
            "Ready"
            if usable or available
            else "Preview"
            if not model.runner
            else "Blocked"
        )
        hint = (
            "Use the prepared local engine."
            if usable
            else "Install and verify the native CKE speech worker."
            if available
            else "No compatible native worker is available for this model."
        )
        state = "Ready" if usable else "Available" if available else "Unavailable"
        capabilities[key] = dict(
            **vars(model),
            installed=usable,
            native_available=available,
            setup_available=setup or available,
            requires_torch_build=key in cke_source.TORCH_BUILDS,
            fit=fit,
            hint="Choose setup in AI Engines to build on this computer."
            if setup and not usable and not available
            else hint,
            state="Setup available"
            if setup and not usable and not available
            else state,
        )
    return {
        "host": host,
        "capabilities": capabilities,
        "source": source,
        "build": built_revision() or (prepared_whisper() or Path()).name,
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
    active = prepared_whisper() if not built_revision() else None
    sample = SAMPLE if SAMPLE.is_file() else ROOT / "tests/asr/calendar.wav"
    with wave.open(str(sample)) as audio:
        duration = audio.getnframes() / audio.getframerate()
    with tempfile.TemporaryDirectory() as tmp:
        start = time.monotonic()
        text = voice_agent.transcribe(
            sample,
            Path(tmp) / "report.json",
            active or CKE,
            voice_agent.DEFAULT_MODEL,
            active or HOME / "run",
            verbatim=True,
        )
        elapsed = time.monotonic() - start
    if not text.strip() or duration <= 0:
        raise ValueError("No speech decoded")
    data = {
        "seconds": elapsed,
        "audio": duration,
        "rtf": elapsed / duration,
        "revision": active.name if active else built_revision(),
        "date": time.strftime("%Y-%m-%d %H:%M"),
    }
    HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=HOME, delete=False) as out:
        json.dump(data, out)
    Path(out.name).replace(HOME / "benchmark.json")
    return dict(data, transcript=text.strip())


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


def reader_destination():
    """Follow the voice player's environment override before the saved SSH host."""
    from engine_deploy import CONFIG
    from urllib.parse import urlsplit

    host = os.getenv("LINUXUTILS_KOKORO_SSH_HOST")
    if host is None:
        try:
            host = (CONFIG / "reader-host").read_text().strip()
        except FileNotFoundError:
            host = ""
        except (OSError, UnicodeError):
            return "Check reader settings"
    if host:
        return host.rsplit("@", 1)[-1][:48]
    url = os.getenv("LINUXUTILS_KOKORO_URL")
    if url:
        try:
            if urlsplit(url).hostname not in ("localhost", "127.0.0.1", "::1"):
                return "Custom speech server"
        except ValueError:
            return "Check reader settings"
    return "This computer"


def task_defaults():
    import screen_ocr
    from voice_picker import whisper_available

    return dict(
        reader=reader_destination(),
        ocr=screen_ocr.default_model(),
        whisper=whisper_available(),
    )


def panel(Gtk, GLib, win, terminal, network=None, link=None, configure=None):
    from gi.repository import Gdk, GdkPixbuf, Pango
    import native_engines
    import engine_deploy as deploy
    from compute_dashboard import machine_list

    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #mesh #studio {background:#0b1320}
    #engine-confirm textview text {background:#08121e;color:#c2e5f5;font:14px monospace}
    #engine-confirm .stage {color:#98bcd6;font:bold 13px "Noto Sans"}
    #mesh #studio .format {color:#9be3dc;font:12px monospace}
    #engine-confirm {background:#101e30;color:#e4f3ff}
    #engine-confirm label {color:#e4f3ff}
    #engine-confirm button {background:#213750;color:#e4f3ff;border:1px solid #426981;
      border-radius:9px;padding:7px 14px;box-shadow:none;text-shadow:none}
    #engine-confirm button:hover {background:#315376}
    #engine-confirm button.suggested-action {background:#52d6ec}
    #engine-confirm button.suggested-action label {color:#10273e}
    #engine-confirm .heading {color:#72e9da;font:bold 19px "Noto Sans"}
    #mesh #studio .hero {background:linear-gradient(108deg,#103745,#192c4b,#30284e);
      border:1px solid #426981;border-radius:14px;padding:14px 18px}
    #mesh #studio .hero-title {font:bold 26px Oswald,sans-serif;color:#f4fcff}
    #mesh #studio .model {background:linear-gradient(114deg,#17283b,#132031);
      border:1px solid #31475f;border-radius:13px;padding:13px}
    #mesh #studio .model.live {background:linear-gradient(114deg,#12343c,#152641);
      border-color:#40dbc9;box-shadow:0 0 7px rgba(64,219,201,.24)}
    #mesh #studio .model:hover {border-color:#85ddff}
    #mesh #studio flowboxchild {padding:4px}
    #mesh #studio .model-name {font:bold 16px "Noto Sans";color:#eff7ff}
    #mesh #studio .glyph {background:#203c5a;color:#7cd7ff;padding:9px;border-radius:10px}
    #mesh #studio .speech {color:#6ee9d7;background:#154348}
    #mesh #studio .voice {color:#d4acff;background:#392d56}
    #mesh #studio .scan {color:#ffd493;background:#4a3929}
    #mesh #studio .category {font:bold 12px "Noto Sans";color:#90b6d7;letter-spacing:1px}
    #mesh #studio .gold {color:#ffd985;font:bold 13px "Noto Sans"}
    #mesh #studio .healthy {color:#71ead0;font:bold 13px "Noto Sans"}
    #mesh #studio button {border-radius:9px;padding:5px 10px}
    #mesh #studio button.target {background:#132438;border:1px dashed #46627c}
    #mesh #studio button.target:drop(active), #mesh #studio button.destination {
      background:linear-gradient(105deg,#174857,#2b365b);border:1px solid #5cdbec}
    #mesh #studio button:checked {background:#235465;border-color:#68d8eb}
    #mesh #studio .primary {background:linear-gradient(110deg,#6cebd7,#65c8ff);color:#0c2131}
    #mesh #studio .meta {color:#b2c7dc;font-size:13px}
    #mesh #studio entry {padding:5px 10px;border-radius:9px}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 605)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11, name="studio")

    def box(parent, vertical=False, style="", expand=False, spacing=9):
        w = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL
            if vertical
            else Gtk.Orientation.HORIZONTAL,
            spacing=spacing,
        )
        if style:
            w.get_style_context().add_class(style)
        parent.pack_start(w, expand, expand, 0)
        return w

    def label(parent, text, style="meta", expand=True):
        w = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=60)
        w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        w.get_style_context().add_class(style)
        parent.pack_start(w, expand, expand, 0)
        return w

    def button(parent, title, cb, style=""):
        b = Gtk.Button(label=title, valign=Gtk.Align.CENTER)
        if style:
            b.get_style_context().add_class(style)
        b.connect("clicked", lambda *_: cb())
        parent.add(b)
        return b

    def strip(parent):
        area = Gtk.ScrolledWindow()
        area.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        area.set_propagate_natural_height(True)
        parent.add(area)
        w = Gtk.Box(spacing=8)
        area.add(w)
        w.viewport_area = area
        return w

    hero = box(root, style="hero")
    titles = box(hero, True, expand=True, spacing=3)
    headline = label(titles, "AI Engine Manager", "hero-title", False)
    summary = label(titles, "Reading local models…", expand=False)
    route = label(titles, "", "healthy", False)
    console_button = button(hero, "›_  Console", lambda: console_open())
    bench = button(hero, "Test Whisper", lambda: refresh(True), "primary")
    bench.set_sensitive(False)

    def open_document(demo=False):
        if not demo:
            win.navigate("OCR images")
        elif defaults["ocr"]:
            win.safe(lambda: win.capture_model(defaults["ocr"], demo))
        else:
            win.navigate("OCR images")

    ocr_results = button(hero, "Open OCR", open_document)
    ocr_test = button(hero, "Try demo", lambda: open_document(True), "primary")
    for control in (ocr_results, ocr_test):
        control.set_no_show_all(True)
    controls = box(root)
    groups = Gtk.ComboBoxText()
    groups.append_text("All models")
    for name in dict.fromkeys(m.group for m in catalog.MODELS.values()):
        groups.append_text(name)
    groups.append_text(native_engines.FILTER)
    groups.set_active(0)
    controls.add(groups)
    search = Gtk.SearchEntry(placeholder_text="Search models or tasks")
    controls.pack_start(search, True, True, 0)
    runnable = Gtk.CheckButton(label="Ready only")
    controls.add(runnable)
    compare = Gtk.ToggleButton(label="Compare")
    controls.add(compare)
    presets = strip(root)
    filters = {
        "All tasks": (),
        "Dictation": ("ASR",),
        "Read aloud": ("TTS",),
        "Documents": ("OCR", "Digestion"),
        "Writing": ("Decode", "Embeddings"),
        "Data & decisions": ("Tables", "Decisions"),
        "Robotics": ("Robotics",),
    }
    choices = []
    for title in filters:
        b = Gtk.RadioButton.new_with_label_from_widget(
            choices[0] if choices else None, title
        )
        b.set_mode(False)
        presets.add(b)
        choices.append(b)
    targets = strip(root)
    target_strip = targets.viewport_area
    for control in (console_button, bench, target_strip):
        control.set_no_show_all(True)
    status = label(
        root,
        "Drop a speech model on a computer or select a destination and click Use.",
        expand=False,
    )
    page = Gtk.ScrolledWindow()
    page.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    root.pack_start(page, True, True, 0)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    page.add(content)
    cards = Gtk.FlowBox(
        selection_mode=Gtk.SelectionMode.NONE,
        homogeneous=True,
        min_children_per_line=1,
        max_children_per_line=3,
        row_spacing=3,
        column_spacing=3,
    )
    content.add(cards)
    empty = label(
        content,
        "No matching models. Clear the search or choose All tasks.",
        expand=False,
    )
    empty.set_no_show_all(True)
    native_info = box(content, True)
    native_info.set_no_show_all(True)
    native_note = label(native_info, "", "accent", False)
    native_note.set_no_show_all(True)
    results = Gtk.ListBox(name="capabilities", selection_mode=Gtk.SelectionMode.NONE)
    results.set_activate_on_single_click(False)
    content.add(results)
    workers = native_engines.Workers(
        Gtk, GLib, root, results, native_note, label, button
    )
    results.connect(
        "row-activated",
        lambda _, row: row.verify.clicked() if row.verify.is_sensitive() else None,
    )
    current = {}
    widgets = {}
    dest = ""
    directory, local = [], set()
    busy = False
    task = False

    def note(message):
        if not workers.closed:
            status.set_text(message)
        return False

    defaults = task_defaults()
    resources = "Reading local models…"
    benchmark_text = ""
    mode = None
    last_hint = None

    def task_mode():
        if groups.get_active():
            group = groups.get_active_text()
            return "ASR" if group == native_engines.FILTER else group
        selected = next((b.get_label() for b in choices if b.get_active()), "All tasks")
        if filters[selected]:
            return filters[selected][0]
        query = search.get_text().strip().casefold()
        if query:
            kinds = {
                m.group
                for m in catalog.MODELS.values()
                if query in f"{m.group} {m.name} {m.task}".casefold()
            }
            if len(kinds) == 1:
                return kinds.pop()
        return "All"

    shortcut = ""

    def selected_route():
        nonlocal last_hint
        pref = deploy.preference()
        key = pref.get("name", "").removeprefix("cke-")
        speech_name = (
            catalog.MODELS[key].name if key in catalog.MODELS else pref.get("title")
        )
        if not speech_name:
            speech_name = "Whisper Base" if defaults["whisper"] else "Voice picker"
        location = pref.get("node") or "This computer"
        ocr = defaults["ocr"]
        ocr_name = catalog.MODELS[ocr].name if ocr else "Setup needed"
        reader = defaults["reader"]
        speech = mode in ("All", "ASR")
        activity = getattr(win, "ocr_activity", "")
        external = shortcut in ("qwen-vl", "indra")
        if external:
            activity = catalog.MODELS[shortcut].name + " · Running via shortcut"
        native_info.set_visible(speech)
        ocr_results.set_visible(mode == "OCR" and hasattr(win, "capture_model"))
        ocr_results.set_label(
            "View progress"
            if "Running" in activity and not external
            else "View result"
            if activity.endswith(("Complete", "Partial"))
            else "Open OCR"
        )
        ocr_test.set_visible(
            mode == "OCR" and hasattr(win, "capture_model") and bool(ocr)
        )
        ocr_test.set_sensitive(not getattr(win, "busy", False))
        for control in (console_button, bench, target_strip):
            control.set_visible(speech)
        summary.set_text(
            resources
            + (benchmark_text if mode == "ASR" and key in ("", "whisper") else "")
        )
        hint = (
            "Drop a speech model on a computer or select a destination and click Use."
        )
        if mode == "All":
            title = "AI Engine Manager"
            line = f"Dictation   {speech_name}     •     Read aloud   Kokoro     •     OCR   {ocr_name}"
        elif mode == "ASR":
            title = "Dictation   /   Speech recognition"
            state = "Default picker"
            if pref:
                state = (
                    "Selected"
                    if pref["node"]
                    else (
                        "Running"
                        if any(
                            r.package.path == workers.active
                            and r.package.name == pref["name"]
                            for r in workers.rows.values()
                        )
                        else "Stopped"
                    )
                )
            limit = f"   ·   {pref['limit']}s max" if pref else ""
            line = f"Start + V    ·    {speech_name}    /    {location}    ·    {state}{limit}"
        elif mode == "TTS":
            title = "Read aloud   /   Text to speech"
            line = (
                f"Start + A    ·    Kokoro 82M    /    {reader}    ·    Reader default"
            )
            hint = "Select text and press Start + A to read it aloud. Start + Alt + X stops playback."
            if reader != "This computer":
                hint += f"   Speech destination: {reader}."
        elif mode == "OCR":
            title = "Documents   /   Screen OCR"
            line = f"Start + Shift + O    ·    {ocr_name}    /    This computer"
            line += "    ·    " + (
                activity.removeprefix(ocr_name + " · ")
                if activity
                else "Ready on demand"
                if ocr
                else "Not installed"
            )
            hint = (
                "Capture text opens the result in OCR & documents and copies it to the clipboard."
                if ocr
                else "Install Indra Tiny to enable local screen text capture."
            )
        else:
            title = {
                "Decode": "Writing",
                "Tables": "Data & decisions",
                "Digestion": "Document processing",
            }.get(mode, mode)
            line = "No system default   ·   Choose a model for each task"
            hint = "Choose a model to see its setup options or run a local example."
        if mode == "All" and activity:
            line += "    ·    " + activity
        headline.set_text(title)
        route.set_text(line)
        if last_hint != mode:
            status.set_text(hint)
            last_hint = mode

    remote_models = {}

    def choose_node(alias):
        nonlocal dest
        dest = alias
        render_targets()
        update_cards()
        note(f"Selected {alias or 'this computer'}. Choose a model below.")
        if alias:
            address = targets_by_name()[alias]

            def probe():
                try:
                    report = deploy.remote(alias, "inspect", "list", address=address)
                    names = report["installed"]
                    text = f"{alias} connected    ·    " + (
                        ", ".join(names) or "No installed speech models yet"
                    )
                except (OSError, ValueError, sp.SubprocessError) as e:
                    text = str(e)
                    report = {}

                def show_probe():
                    if dest == alias and targets_by_name().get(alias) == address:
                        remote_models[alias] = report
                        update_cards()
                        if not task:
                            note(text)

                GLib.idle_add(show_probe)

            threading.Thread(target=probe, daemon=True).start()

    def connect(ip):
        if link:
            link(ip)
            render_targets()
        elif configure:
            configure()
        else:
            note("Connect a trusted computer under Network first.")

    def targets_by_name():
        if not network:
            return {}
        extra = {k: g["ip"] for k, g in deploy.approved_nodes(network).items()}
        return {**extra, **network["nodes"]}

    def forget():
        deploy.unlink(network, dest)
        choose_node("")
        note(
            "Disconnected from speech routing. Services on the other computer were left running."
        )

    def connect_peer(ip, key=None):
        import peer_access

        peer = next((r for r in directory if r["ip"] == ip), None)
        hub = next((r for r in directory if r["role"] == "hub"), None)
        names = peer_access.known_aliases()
        if not peer or not hub or not names:
            connect(ip)
            return
        dialog = Gtk.Dialog(title="Connect for speech", transient_for=win, modal=True)
        dialog.set_name("engine-confirm")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(
            "Check & connect", Gtk.ResponseType.OK
        ).get_style_context().add_class("suggested-action")
        body = dialog.get_content_area()
        body.set_spacing(12)
        body.set_border_width(20)
        label(body, "Connect for speech", "heading", False)
        body.add(
            Gtk.Label(label=f"{peer['name']}   ·   {ip}   ·   WireGuard", xalign=0)
        )
        body.add(
            Gtk.Label(
                label="Choose the saved SSH login for this computer. Its identity must already be trusted.\nOnly the speech helper is sent for setup and checks. Dictation requires separate approval.",
                xalign=0,
            )
        )

        def picker(title, device):
            body.add(Gtk.Label(label=title, xalign=0))
            menu = Gtk.ComboBoxText()
            for i, name in enumerate(names):
                menu.append_text(name)
                if name.lower() == device.lower():
                    menu.set_active(i)
            body.add(menu)
            return menu

        login = picker("Computer login", peer["name"])
        via = (
            picker("Connect through " + hub["name"], hub["name"])
            if ip != network["hub"]
            else login
        )
        dialog.show_all()
        approved = dialog.run() == Gtk.ResponseType.OK
        alias, hub_alias = login.get_active_text(), via.get_active_text()
        dialog.destroy()
        if not approved:
            return
        if not alias or not hub_alias:
            note("Choose a saved login for both computers.")
            return
        note("Checking the connection to " + peer["name"] + "…")

        def done():
            if not workers.closed:
                choose_node(alias)
                if key:
                    action(key, alias)
            return False

        def verify():
            try:
                deploy.approve(network, peer["name"], ip, alias, hub_alias)
                GLib.idle_add(done)
            except (ValueError, OSError, sp.SubprocessError, KeyError):
                GLib.idle_add(
                    note,
                    "Could not verify that computer. Check the saved SSH login and WireGuard connection.",
                )

        threading.Thread(target=verify, daemon=True).start()

    def render_targets():
        for w in targets.get_children():
            targets.remove(w)
        label(targets, "RUN ON", "category", False).set_line_wrap(False)
        for name, ip, alias in machine_list(targets_by_name(), directory, local):
            node = alias or ""
            if ip and not alias:
                b = button(targets, "+  " + name, lambda x=ip: connect_peer(x))
                b.set_tooltip_text("Connect this WireGuard device for speech")
            else:
                b = button(
                    targets,
                    ("◉  " if dest == node else "○  ")
                    + (name if node else "This computer"),
                    lambda n=node: choose_node(n),
                    "destination" if dest == node else "target",
                )
            b.drag_dest_set(
                Gtk.DestDefaults.ALL,
                [
                    Gtk.TargetEntry.new(
                        "application/x-lu-engine", Gtk.TargetFlags.SAME_APP, 1
                    )
                ],
                Gdk.DragAction.COPY,
            )

            def drop(_, context, x, y, selection, info, stamp, n=node, addr=ip):
                key = selection.get_data().decode()
                if key in widgets:
                    if addr and not n:
                        GLib.idle_add(connect_peer, addr, key)
                    else:
                        GLib.idle_add(action, key, n)

            b.connect("drag-data-received", drop)
        button(targets, "+ Computer", lambda: connect(None))
        if network and dest in deploy.approved_nodes(network):
            button(targets, "Disconnect", forget)
        button(targets, "Reset Start+V", reset)
        targets.show_all()

    def reset():
        if not task:
            deploy.save({})
            selected_route()
            note("Default voice picker restored. Running services are unchanged.")

    def update_directory(rows, ips):
        nonlocal directory, local
        directory, local = rows, ips
        if not workers.closed:
            render_targets()
        return False

    root.update_directory = update_directory

    def state(key, node):
        if not node and key == "kokoro":
            return "Reader default", "How to use"
        if not node and key == defaults["ocr"]:
            return "OCR default", "Capture text"
        row = workers.rows.get("cke-" + key)
        item = current.get(key, {})
        if node:
            if key in worker_release.MODELS:
                report = remote_models.get(node)
                if report:
                    if "cke-" + key in report["installed"]:
                        return "Installed", "Use for Start+V"
                    if key not in report["available"]:
                        return "Needs release", "Details"
                return "Remote", "Set up & use"
            return "Local only", "Details"
        if row and row.package.usable:
            return (
                "Running" if row.package.path == workers.active else "Installed"
            ), "Use for Start+V"
        if (
            item.get("native_available")
            or key == "tiny"
            or (key == "whisper" and deploy.whisper_bundle())
        ):
            return (
                "Prepared" if key == "whisper" and item.get("installed") else "Download"
            ), "Set up & use" if item.get("native_available") else "Build & install"
        if item.get("installed"):
            return "Ready", "Run"
        if key in ("qwen", "digest", "embedding", "indra"):
            return (
                "Installed" if model_runner.verified(key) else "Download"
            ), "Run" if model_runner.verified(key) else "Install & run"
        return "Preview", "Find options"

    # One console per manager. Hiding this window never signals the worker.
    console = Gtk.Window(
        title="CKE • Build & service console",
        transient_for=win,
        destroy_with_parent=True,
    )
    console.set_name("engine-confirm")
    console.set_default_size(780, 460)
    console.set_border_width(18)
    console.connect("delete-event", lambda w, *_: w.hide_on_delete())
    pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    console.add(pane)
    heading = label(pane, "CKE service console", "heading", False)
    phase = label(
        pane, "Choose a speech model to see its setup output.", "stage", False
    )
    scroll = Gtk.ScrolledWindow()
    pane.pack_start(scroll, True, True, 0)
    output = Gtk.TextView(
        editable=False,
        cursor_visible=False,
        monospace=True,
        wrap_mode=Gtk.WrapMode.CHAR,
        top_margin=12,
        bottom_margin=12,
        left_margin=12,
        right_margin=12,
    )
    scroll.add(output)
    log = output.get_buffer()
    bar = box(pane)
    follow = Gtk.CheckButton(label="Follow output", active=True)
    bar.add(follow)
    bar.pack_start(Gtk.Label(), True, True, 0)
    verify = button(bar, "Check server", lambda: check_server())
    button(bar, "Hide console", console.hide, "suggested-action")

    def append(line):
        if workers.closed:
            return False
        log.insert(log.get_end_iter(), line.replace(chr(0), "") + "\n")
        if log.get_line_count() > 10000:
            log.delete(log.get_start_iter(), log.get_iter_at_line(500))
        if follow.get_active():
            output.scroll_to_iter(log.get_end_iter(), 0, False, 0, 1)
        if line.startswith(
            (
                "1/4",
                "2/4",
                "3/4",
                "4/4",
                "GET http",
                "Connecting LinuxUtilities",
                "Service already",
                "$ linuxutilities asr start",
            )
        ):
            phase.set_text(line[:112])
        return False

    def console_open():
        console.show_all()
        console.present()
        if not task and not log.get_char_count() and deploy.preference():
            check_server()

    def check_server():
        if task:
            return
        saved = deploy.preference()
        if not saved:
            phase.set_text("Choose Use for Start+V to link a model first.")
            return
        launch(
            [sys.executable, "-u", deploy.__file__, "health"],
            saved["title"],
            saved["node"],
            True,
        )

    def launch(args, name, node, check=False):
        nonlocal task
        task = True
        verify.set_sensitive(False)
        update_cards()
        heading.set_text(name + "   /   " + (node or "This computer"))
        phase.set_text("Checking server…" if check else "Preparing speech service…")
        if not check:
            log.set_text("")
        append("── " + time.strftime("%H:%M:%S") + "   " + heading.get_text() + " ──")
        console_open()

        def finish(ok, message):
            nonlocal task
            task = False
            if not workers.closed:
                verify.set_sensitive(True)
                phase.set_text(
                    (
                        "Server verified   •   Start+V linked"
                        if ok
                        else "Action failed   •   Review output below"
                    )
                )
                note(message)
                update_cards()
                refresh()
            return False

        def work():
            last = ""
            try:
                with sp.Popen(
                    args, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, errors="replace"
                ) as proc:
                    for line in proc.stdout:
                        GLib.idle_add(append, line.rstrip())
                        if line.strip():
                            last = line.strip()
                    ok = proc.wait() == 0
            except OSError as exc:
                ok = False
                last = str(exc)
                GLib.idle_add(append, last)
            GLib.idle_add(finish, ok, last[:260] or "Check the selected computer.")

        threading.Thread(target=work, daemon=True).start()

    def action(key, node):
        if task:
            note("Finish the current setup first.")
            return
        model = catalog.MODELS[key]
        availability, title = state(key, node)
        if title == "How to use":
            note(
                "Highlight text in any app and press Start + A. The reader sends it to "
                + defaults["reader"]
                + " when you play it."
            )
            return
        if title == "Capture text":
            if hasattr(win, "capture_model"):
                win.safe(lambda: win.capture_model(key))
                return
            try:
                sp.Popen([sys.executable, str(ROOT / "scripts/screen_ocr.py")])
            except OSError as exc:
                note(str(exc))
            return
        if title in ("Find options", "Details"):
            if node and availability == "Local only":
                choose_node("")
                note(
                    "Selected this computer. Remote setup currently supports speech recognition."
                )
                return
            if model.group == "ASR":
                note(
                    f"{model.name} needs a compatible release. Try TinyASR or choose a linked computer with this model."
                )
            else:
                note(
                    f"{model.name} has no desktop installer yet. Showing ready alternatives in {model.group}."
                )
            choices[0].set_active(True)
            groups.set_active(
                next(i for i, r in enumerate(groups.get_model()) if r[0] == model.group)
            )
            search.set_text("")
            return
        if title == "Run" and key in CATALOG:
            try:
                terminal([sys.executable, str(Path(__file__).resolve()), "run", key])
            except OSError as exc:
                note(str(exc))
            return
        speech = key in worker_release.MODELS
        computer = node or "this computer"
        dialog = Gtk.MessageDialog(
            transient_for=win,
            modal=True,
            title="LinuxUtilities • AI Engine Manager",
            text=f"{title}  ·  {model.name}",
            buttons=Gtk.ButtonsType.CANCEL,
        )
        detail = f"{computer.capitalize() if not node else node}    •    {format_info(key) or model.name}\n\n"
        if speech:
            detail += (
                f"Future Start+V recordings will be sent to {node} over SSH. A temporary speech helper runs there. "
                if node
                else "Recordings stay on this computer. "
            )
            detail += "\nStart+V will use this model for notes up to 27 seconds. Finish any dictation first.\n\nFollow setup and server checks in the CKE console. "
        if (
            availability in ("Download", "Prepared", "Remote")
            or title == "Install & run"
        ):
            detail += (
                "If needed, download the model and CKE source, then compile on the selected computer. "
                "Requires GCC, Make, development libraries and Python with venv. Allow 2 GB of temporary space. "
            )
        if not speech:
            detail += "Opens a local terminal for the sample run. "
        dialog.set_name("engine-confirm")
        dialog.set_border_width(12)
        dialog.format_secondary_text(detail.strip())
        dialog.add_button(title, Gtk.ResponseType.OK).get_style_context().add_class(
            "suggested-action"
        )
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        approved = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        if not approved:
            return
        if not speech:
            try:
                terminal(
                    [sys.executable, str(Path(__file__).resolve()), "prepare", key]
                )
            except OSError as exc:
                note(str(exc))
            return
        address = targets_by_name()[node] if node else ""
        args = [sys.executable, "-u", deploy.__file__, key, node, address, "install"]
        note(f"Preparing {model.name} on {computer}…")
        launch(args, model.name, node)

    formats = {}
    providers = {
        "whisper": "openai.png",
        "whisper-large": "openai.png",
        "tiny": "TelegramMessenger.png",
        "parakeet": "NVIDIA.png",
        "gemma": "google-deepmind.png",
        "tabpfn": "PriorLabs.jpg",
        "docling": "docling-project.png",
    }

    def format_info(key):
        if not dest and key == "qwen-vl" and defaults["ocr"] == key:
            return "GGUF · Q4_K_M + Q8_0"
        if dest:
            return remote_models.get(dest, {}).get("formats", {}).get("cke-" + key, "")
        item = workers.rows.get("cke-" + key)
        if item and item.package.usable:
            return deploy.model_format(item.package.path)
        if key in ("qwen", "digest", "embedding"):
            return "Source · GGUF · Q4_K_M"
        if not current.get(key, {}).get("native_available") and key == "tiny":
            return "Build · TZF3"
        return ""

    names = {
        "ASR": ("Speech recognition", "audio-input-microphone-symbolic", "speech"),
        "TTS": ("Read aloud", "audio-volume-high-symbolic", "voice"),
        "Decode": ("Writing", "accessories-text-editor-symbolic", "voice"),
        "OCR": ("Document reader", "scanner-symbolic", "scan"),
    }
    order = list(
        dict.fromkeys(
            [
                "whisper",
                "tiny",
                "parakeet",
                "kokoro",
                "indra",
                "qwen",
                "digest",
                "embedding",
                *catalog.MODELS,
            ]
        )
    )
    for key in order:
        model = catalog.MODELS[key]
        category, icon, color = names.get(
            model.group, (model.group, "applications-science-symbolic", "other")
        )
        tile = Gtk.EventBox(visible_window=False)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        tile.add(card)
        card.get_style_context().add_class("model")
        header = box(card)
        artwork = (
            "QwenLM.jpg"
            if model.name.startswith("Qwen")
            else "cohere-ai.png"
            if key.startswith("cohere")
            else providers.get(key)
        )
        try:
            if artwork:
                path = ROOT / "assets/model-icons" / artwork
                glyph = Gtk.Image.new_from_pixbuf(
                    GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 40, 40, True)
                )
                glyph.set_tooltip_text("Project or publisher · " + path.stem)
            else:
                raise FileNotFoundError
        except (GLib.Error, FileNotFoundError):
            glyph = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR)
            glyph.get_style_context().add_class("glyph")
            glyph.get_style_context().add_class(color)
        header.add(glyph)
        titles_box = box(header, True, expand=True, spacing=2)
        label(titles_box, category.upper(), "category", False).set_line_wrap(False)
        title = label(titles_box, model.name, "model-name", False)
        title.set_max_width_chars(23)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_tooltip_text(model.name)
        formats[key] = label(titles_box, "", "format", False)
        formats[key].set_no_show_all(True)
        formats[key].set_line_wrap(False)
        formats[key].set_tooltip_text(
            "Weight format and numeric precision. Source and Build describe the setup recipe."
        )
        task_text = label(card, model.task, "meta", True)
        task_text.set_max_width_chars(28)
        bottom = box(card)
        desc = label(bottom, "Checking…", "gold")
        run = button(bottom, "Checking…", lambda k=key: action(k, dest))
        run.set_sensitive(False)
        cards.add(tile)
        if model.group == "ASR":
            tile.drag_source_set(
                Gdk.ModifierType.BUTTON1_MASK,
                [
                    Gtk.TargetEntry.new(
                        "application/x-lu-engine", Gtk.TargetFlags.SAME_APP, 1
                    )
                ],
                Gdk.DragAction.COPY,
            )
            tile.connect(
                "drag-data-get",
                lambda w, c, s, i, t, k=key: s.set(s.get_target(), 8, k.encode()),
            )
        widgets[key] = (tile, card, desc, run, task_text)

    def display_order():
        first = defaults["ocr"] if mode == "OCR" else None
        return sorted(order, key=lambda key: key != first)

    for key, widgets_for_model in widgets.items():
        widgets_for_model[0].get_parent().model_key = key
    rank = dict(zip(order, range(len(order))))
    cards.set_sort_func(
        lambda left, right: rank[left.model_key] - rank[right.model_key]
    )

    def visible(key):
        model = catalog.MODELS[key]
        wanted = (
            next((filters[b.get_label()] for b in choices if b.get_active()), None)
            if not groups.get_active()
            else None
        )
        return (
            (not wanted or model.group in wanted)
            and (not groups.get_active() or groups.get_active_text() == model.group)
            and (
                not runnable.get_active()
                or state(key, dest)[0]
                in ("Ready", "Installed", "Running", "Prepared", "OCR default")
            )
            and (
                search.get_text().strip().casefold()
                in f"{model.group} {model.name} {model.task}".casefold()
            )
        )

    def update_cards(*_):
        nonlocal mode, dest
        new_mode = task_mode()
        if mode != new_mode:
            mode = new_mode
            defaults.update(task_defaults())
            if mode not in ("All", "ASR") and dest:
                dest = ""
                render_targets()
        rank.update({key: i for i, key in enumerate(display_order())})
        cards.invalidate_sort()
        found = 0
        compact = compare.get_active()
        cards.set_max_children_per_line(1 if compact else 3)
        for key, (tile, card, desc, run, details) in widgets.items():
            match = visible(key)
            tile.get_parent().set_visible(match)
            found += int(match)
            card.set_orientation(
                Gtk.Orientation.HORIZONTAL if compact else Gtk.Orientation.VERTICAL
            )
            card.get_children()[0].set_size_request(255 if compact else -1, -1)
            avail, title = state(key, dest)
            model = catalog.MODELS[key]
            budget = f"   ·   {model.ram} GB suggested" if compact and model.ram else ""
            metadata = format_info(key)
            formats[key].set_text(metadata)
            formats[key].set_visible(bool(metadata))
            details.set_text(model.task + budget)
            details.set_max_width_chars(38 if compact else 28)
            desc.set_text(avail)
            run.set_label(title)
            run.set_sensitive(not task)
            for w, style, enabled in (
                (card, "live", avail in ("Running", "OCR default", "Reader default")),
                (
                    desc,
                    "healthy",
                    avail
                    in (
                        "Installed",
                        "Running",
                        "Ready",
                        "OCR default",
                        "Reader default",
                    ),
                ),
                (run, "primary", title not in ("Find options", "Details")),
            ):
                ctx = w.get_style_context()
                (ctx.add_class if enabled else ctx.remove_class)(style)
        special = groups.get_active_text() == native_engines.FILTER
        empty.set_visible(not found and not special)
        results.set_visible(special)
        results.invalidate_filter()
        selected_route()

    results.set_filter_func(
        lambda line: (
            search.get_text().casefold()
            in (line.package.title + " " + line.package.detail).casefold()
        )
    )
    for widget, signal in (
        (search, "search-changed"),
        (runnable, "toggled"),
        (compare, "toggled"),
    ):
        widget.connect(signal, update_cards)

    def select_group(*_):
        if groups.get_active():
            group = groups.get_active_text()
            if group == native_engines.FILTER:
                group = "ASR"
            preset = next(
                (b for b in choices if group in filters[b.get_label()]), choices[0]
            )
            with preset.handler_block(preset.preset_handler):
                preset.set_active(True)
        update_cards()

    groups.connect("changed", select_group)
    for b in choices:
        b.preset_handler = b.connect(
            "toggled",
            lambda widget: (
                (groups.set_active(0), update_cards()) if widget.get_active() else None
            ),
        )

    def first(*_):
        if groups.get_active_text() == native_engines.FILTER:
            for line in results.get_children():
                if line.get_child_visible() and line.verify.is_sensitive():
                    line.verify.clicked()
                    break
        else:
            for k in display_order():
                if visible(k):
                    action(k, dest)
                    break

    search.connect("activate", first)

    def show(data, error):
        nonlocal busy, resources, benchmark_text
        defaults.update(task_defaults())
        busy = False
        if workers.closed:
            return False
        if data:
            current.update(data["capabilities"])
            host = data["host"]
            text = f"{host['threads']} CPU threads   ·   {host['available']:.1f} GB free memory   ·   {host['disk']:.0f} GB free disk"
            resources = text
            benchmark_text = ""
            timing = data["benchmark"]
            if timing.get("revision") == data["build"] and isinstance(
                timing.get("rtf"), (float, int)
            ):
                benchmark_text = f"   ·   Whisper {timing['rtf']:.2f}× audio duration"
            bench.set_sensitive(current["whisper"]["installed"])
        if error:
            note(error)
        update_cards()
        return False

    def refresh(run=False):
        nonlocal busy
        if busy or workers.closed:
            return
        workers.refresh()
        busy = True
        if run:
            note("Timing a bundled speech sample…")

        def read_data():
            try:
                if run:
                    sample = benchmark()
                    GLib.idle_add(
                        note,
                        f"Whisper · {sample['seconds']:.2f}s   “{sample['transcript']}”",
                    )
                GLib.idle_add(show, inventory(), "")
            except Exception as e:
                GLib.idle_add(show, None, str(e))

        threading.Thread(target=read_data, daemon=True).start()

    def show_ocr():
        search.set_text("")
        runnable.set_active(False)
        groups.set_active(
            next(i for i, row in enumerate(groups.get_model()) if row[0] == "OCR")
        )

    def poll_shortcut():
        nonlocal shortcut
        if workers.closed:
            return False
        if root.get_mapped() and mode in ("All", "OCR"):
            import screen_ocr

            reading = screen_ocr.shortcut_running()
            if shortcut != reading:
                shortcut = reading
                selected_route()
        return True

    GLib.timeout_add_seconds(1, poll_shortcut)
    root.show_ocr = show_ocr
    root.refresh_header = selected_route
    root.refresh_models = refresh
    root.workers_changed = update_cards
    render_targets()
    root.connect("map", lambda *_: refresh())
    return root


def execute(key, rebuild=False, build_tools=False):
    model = catalog.MODELS[key]
    ready = installed(key) if key in CATALOG else model_runner.verified(key)
    if not build_tools:
        if rebuild or not ready:
            name = worker_release.provision(key)
            print("Installed and verified", name)
            return
        if key not in CATALOG:
            raise ValueError("No native worker available for this model")
    if build_tools:
        fit, hint = catalog.assess(key, catalog.resources(HOME), rebuild or not ready)
    if build_tools and fit in ("Preview", "Blocked"):
        raise ValueError(hint)
    if build_tools and fit == "Caution":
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
    elif (
        len(sys.argv) == 3
        and sys.argv[1] == "prepare"
        and sys.argv[2] in ("qwen", "digest", "embedding", "indra")
    ):
        model_runner.run(sys.argv[2])
        if sys.stdin.isatty():
            input("Press Enter to close.")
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
