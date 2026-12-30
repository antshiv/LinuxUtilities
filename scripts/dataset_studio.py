"""Dataset views shared by the AI Lab dashboard and training workflow."""

import math
import subprocess
import time
from collections import Counter

import gi

gi.require_version("Gtk", "3.0")
import ai_lab_data as data
import dataset_store as store
from gi.repository import Gtk, Pango


def add(parent, child, grow=False):
    parent.pack_start(child, grow, grow, 0)
    return child


def box(parent, vertical=False, style="", grow=False, gap=8):
    widget = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL
        if vertical
        else Gtk.Orientation.HORIZONTAL,
        spacing=gap,
    )
    if style:
        widget.get_style_context().add_class(style)
    return add(parent, widget, grow)


def label(parent, text, style="small", grow=False, wrap=False):
    widget = Gtk.Label(label=text, xalign=0)
    widget.get_style_context().add_class(style)
    if wrap:
        widget.set_line_wrap(True)
        widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        widget.set_max_width_chars(24)
    if grow and not wrap:
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    return add(parent, widget, grow)


def combo(parent, choices):
    w = add(parent, Gtk.ComboBoxText())
    for item in choices:
        w.append_text(item)
    if choices:
        w.set_active(0)
    return w


def table(parent, titles, height=142):
    scroll = add(parent, Gtk.ScrolledWindow(), True)
    scroll.set_min_content_height(height)
    model = Gtk.ListStore(*([str] * len(titles)))
    view = Gtk.TreeView(model=model)
    for i, (title, width) in enumerate(titles):
        cell = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END, ypad=8, xpad=7)
        col = Gtk.TreeViewColumn(title, cell, text=i)
        col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        col.set_fixed_width(width)
        col.set_resizable(True)
        col.set_expand(i == 1)
        view.append_column(col)
    scroll.add(view)
    return view


def selected(view):
    model, it = view.get_selection().get_selected()
    return model.get_path(it).get_indices()[0] if it is not None else None


class DatasetStudio:
    def __init__(self, lab, page):
        self.lab = lab
        self.button = lab.button
        self.raw = []
        self.reviewed = []
        self.kind = "intent"
        self.source = ""
        self.snapshot = None
        self.snapshots = []
        self.results = []
        self.mapped_source = None
        self.info = box(lab.dataset_panel, True)
        label(self.info, "Dataset inspector", "goal")
        self.ring = add(self.info, Gtk.DrawingArea())
        self.ring.set_size_request(120, 98)
        self.ring.connect("draw", self.draw_ring)
        self.health = label(self.info, "", "small")
        self.health.set_xalign(0.5)
        self.gauge = add(self.info, Gtk.ProgressBar())
        self.gauge.get_style_context().add_class("training")
        self.details = label(self.info, "", "small", True, True)
        self.details.set_max_width_chars(15)
        self.details.set_width_chars(14)
        body = box(page, True, "studio", True, 10)
        body.set_border_width(14)
        row = box(body)
        label(row, "Dataset Studio", "hero", True)
        self.button(row, "Import local file", self.import_file, True)
        self.button(row, "Approved library", lambda: self.go("Library"))
        self.tabs = add(body, Gtk.StackSwitcher(homogeneous=True))
        self.stack = add(body, Gtk.Stack(), True)
        self.stack.set_homogeneous(False)
        self.tabs.set_stack(self.stack)
        for name, build in [
            ("Discovery", self.discovery),
            ("Cleaning", self.cleaning),
            ("Compatibility", self.compatibility),
            ("Snapshots", self.lineage),
            ("Library", lab.library),
        ]:
            panel = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL
                if name == "Library"
                else Gtk.Orientation.VERTICAL,
                spacing=10,
            )
            self.stack.add_titled(panel, name, name)
            build(panel)
        self.stack.connect(
            "notify::visible-child-name", lambda *_: lab.safe(self.update)
        )
        self.local("intent")
        self.refresh_registry()

    def draw_ring(self, w, c):
        x = w.get_allocated_width() / 2
        ratio = self.gauge.get_fraction()
        for value, color in [(1, (0.16, 0.24, 0.34)), (ratio, (0.2, 0.85, 0.87))]:
            c.set_source_rgb(*color)
            c.set_line_width(7)
            c.arc(x, 49, 41, -math.pi / 2, math.tau * value - math.pi / 2)
            c.stroke()
        c.set_font_size(16)
        c.set_source_rgb(0.88, 0.95, 1)
        text = f"{ratio:.1%}"
        c.move_to(x - c.text_extents(text).width / 2, 55)
        c.show_text(text)

    def go(self, name):
        self.stack.set_visible_child_name(name)

    def discovery(self, page):
        row = box(page)
        self.provider = combo(row, ["Personal datasets", "Hugging Face", "Kaggle"])
        self.query = add(row, Gtk.SearchEntry(), True)
        self.query.set_placeholder_text("Find a collection")
        self.query.connect("activate", lambda *_: self.lab.safe(self.search))
        self.button(row, "Search", self.search)
        self.catalog = add(page, Gtk.Stack())
        self.catalog.set_homogeneous(False)
        self.cards = Gtk.Grid(
            column_spacing=10, row_spacing=10, column_homogeneous=True
        )
        self.catalog.add_named(self.cards, "local")
        self.counters = {}
        for i, kind in enumerate(["intent", "dictation", "ocr", "voice"]):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            tile.get_style_context().add_class("tile")
            self.cards.attach(tile, i % 2, i // 2, 1, 1)
            head = box(tile)
            add(
                head,
                Gtk.Image.new_from_icon_name(
                    {
                        "intent": "utilities-terminal-symbolic",
                        "dictation": "audio-input-microphone-symbolic",
                        "ocr": "image-x-generic-symbolic",
                        "voice": "audio-volume-high-symbolic",
                    }[kind],
                    Gtk.IconSize.BUTTON,
                ),
            )
            label(head, store.NAMES[kind], "goal", True)
            self.counters[kind] = label(head, "", "badge")
            line = box(tile)
            label(line, store.FEATURES[kind], "small", True)
            self.button(line, "Preview rows", lambda k=kind: self.local(k))
        self.remote = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.catalog.add_named(self.remote, "remote")
        label(
            self.remote,
            "Public search sends your query to the provider. Check licensing before use.",
            "small",
            wrap=True,
        )
        self.hits = table(
            self.remote,
            [("Source", 120), ("Dataset", 295), ("Access / license", 156)],
            112,
        )
        buttons = box(self.remote)
        self.button(buttons, "Preview public sample", self.preview_remote)
        self.button(buttons, "Open source", self.open_source)
        self.provider.connect("changed", lambda *_: self.lab.safe(self.change_source))
        bar = box(page)
        self.title = label(bar, "", "goal", True)
        self.button(bar, "Open cleaning workbench", lambda: self.go("Cleaning"), True)
        self.preview = table(
            page,
            [("Row", 55), ("Text", 290), ("Action / original", 160), ("Status", 128)],
            116,
        )
        self.mapping = box(page, False, "tile")
        self.mapping.set_no_show_all(True)
        self.columns = []
        for caption in ["Text", "Action"]:
            label(self.mapping, caption)
            self.columns.append(combo(self.mapping, []))
        self.button(self.mapping, "Map columns", self.apply_mapping)

    def change_source(self):
        self.query.set_text("")
        remote = self.provider.get_active() != 0
        self.catalog.set_visible_child_name("remote" if remote else "local")
        self.query.set_placeholder_text(
            "Search public datasets" if remote else "Find a collection"
        )
        self.hits.get_model().clear()
        self.results = []
        if not remote:
            self.local(self.kind)
        else:
            self.raw = []
            self.mapped_source = None
            self.mapping.hide()
            self.source = "Choose a public sample"
            self.recompute()

    def search(self):
        provider = self.provider.get_active_text()
        q = self.query.get_text().strip()
        if not self.provider.get_active():
            for kind, name in store.NAMES.items():
                if (
                    q.lower()
                    in (kind + " " + name + " " + store.FEATURES[kind]).lower()
                ):
                    self.local(kind)
                    return
            raise ValueError("No matching personal collection.")

        def done(results):
            if self.provider.get_active_text() != provider:
                return
            self.results = results
            model = self.hits.get_model()
            model.clear()
            for name, info in results:
                model.append([provider, name, info])
            if results:
                self.hits.set_cursor(0)
            self.lab.status.set_text(
                f"{len(results)} public results. Check source terms."
            )

        self.lab.background(
            lambda: store.search(provider, q), done, "Searching public catalog…"
        )

    def remote_selection(self):
        idx = selected(self.hits)
        if idx is None:
            raise ValueError("Select a public dataset first.")
        return self.provider.get_active_text(), self.results[idx][0]

    def open_source(self):
        provider, ref = self.remote_selection()
        base = (
            "https://huggingface.co/datasets/"
            if provider == "Hugging Face"
            else "https://www.kaggle.com/datasets/"
        )
        subprocess.Popen(["xdg-open", base + ref])

    def preview_remote(self):
        provider, ref = self.remote_selection()

        def done(pair):
            if (
                provider == self.provider.get_active_text()
                and selected(self.hits) is not None
                and self.remote_selection()[1] == ref
            ):
                self.stage(pair[0], provider + " / " + pair[1])

        self.lab.background(
            lambda: store.remote_preview(provider, ref), done, "Fetching public sample…"
        )

    def import_file(self):
        path = self.lab.chooser(
            "Import desktop commands", ["*.csv", "*.json", "*.jsonl"]
        )
        if path:
            with path.open("rb") as stream:
                rows = store.parse_file(path.name, stream.read(store.LIMIT + 1))
            self.provider.set_active(0)
            self.go("Discovery")
            self.stage(rows, path.name)

    def stage(self, rows, source):
        if not rows:
            raise ValueError("No sample rows available.")
        self.mapping_keys = []
        self.raw = []
        self.source = source
        self.kind = "intent"
        self.mapped_source = rows
        names = list(rows[0])
        for widget, defaults in zip(
            self.columns,
            [
                ("utterance", "text", "phrase"),
                ("intent", "action", "label", "original"),
            ],
        ):
            widget.remove_all()
            for key in names:
                widget.append_text(key)
            widget.set_active(
                next((names.index(k) for k in defaults if k in names), -1)
            )
        self.mapping.set_no_show_all(False)
        self.mapping.show_all()
        self.mapping.set_no_show_all(True)
        self.recompute()
        model = self.preview.get_model()
        for i, row in enumerate(rows[:100]):
            model.append([str(i + 1), str(row)[:500], "", "Unmapped"])
        self.title.set_text(f"{len(rows)} rows · {source}")
        self.lab.status.set_text(
            "Map a phrase and a desktop action to import this sample."
        )

    def apply_mapping(self):
        text, action = [w.get_active_text() for w in self.columns]
        if not text or not action:
            raise ValueError("Choose a text and action column.")
        self.raw = store.mapped(self.mapped_source, text, action)
        self.mapping_keys = [text, action]
        self.recompute()
        self.go("Cleaning")
        self.lab.status.set_text("Only eligible rows enter a snapshot.")

    def local(self, kind):
        self.mapping.hide()
        self.mapped_source = None
        self.kind = kind
        self.source = store.NAMES[kind]
        self.raw = data.examples(kind)
        self.recompute()

    def cleaning(self, page):
        panel = box(page, True, "tile")
        self.clean_title = label(panel, "", "brand", True)
        recipe = box(panel)
        self.trim = add(recipe, Gtk.CheckButton(label="Normalize spacing", active=True))
        self.dedupe = add(recipe, Gtk.CheckButton(label="Deduplicate", active=True))
        for widget in [self.trim, self.dedupe]:
            widget.connect("toggled", lambda *_: self.lab.safe(self.recompute))
        self.button(recipe, "Validate rows", self.recompute)
        self.audit = label(panel, "", "small", wrap=True)
        self.rows = table(
            page,
            [
                ("Row", 55),
                ("Clean text", 295),
                ("Action / original", 168),
                ("Status", 145),
            ],
            167,
        )
        self.rows.get_selection().connect("changed", self.diff)
        pair = box(page)
        pair.set_homogeneous(True)
        self.diff_labels = []
        for name, style in [("Before", "before"), ("After", "after")]:
            part = box(pair, True, "tile", True)
            part.get_style_context().add_class(style)
            label(part, name, "goal")
            item = label(part, "", "small", True, True)
            item.set_lines(3)
            item.set_ellipsize(Pango.EllipsizeMode.END)
            self.diff_labels.append(item)
        row = box(page)
        self.button(row, "Check compatibility", lambda: self.go("Compatibility"))
        self.button(row, "Create snapshot", self.seal, True)

    def diff(self, *_):
        i = selected(self.rows)
        for w in self.diff_labels:
            w.set_text("")
        if i is not None and i < len(self.raw):
            for w, row in zip(self.diff_labels, [self.raw[i], self.reviewed[i][0]]):
                w.set_text(row["text"][:500] or "Missing text")

    def recompute(self):
        self.reviewed = store.review(
            self.raw, self.trim.get_active(), self.dedupe.get_active()
        )
        self.title.set_text(self.source + f"   /   {len(self.raw)} rows")
        self.clean_title.set_text(self.source)
        counts = Counter(s for _, s in self.reviewed)
        summary = (
            "    ·    ".join(f"{name}  {n}" for name, n in counts.items())
            or "Select a dataset or map imported columns first."
        )
        self.audit.set_text(summary)
        for view, limit in [(self.rows, 10000), (self.preview, 100)]:
            model = view.get_model()
            model.clear()
            for i, (row, status) in enumerate(self.reviewed[:limit]):
                model.append(
                    [str(i + 1), row["text"][:300], row["original"][:180], status]
                )
            if len(model):
                view.set_cursor(0)
        self.update()

    def compatibility(self, page):
        self.compat_title = label(page, "", "brand")
        label(page, "01   /   MODEL COMPATIBILITY", "group")
        cards = box(page)
        cards.set_homogeneous(True)
        self.models = {}
        for k, title in [
            ("dictation", "Whisper"),
            ("ocr", "OCR"),
            ("voice", "TTS"),
            ("intent", "CKE Intent"),
        ]:
            tile = box(cards, True, "tile", True)
            label(tile, title, "goal")
            label(tile, store.FEATURES[k], "small", wrap=True)
            self.models[k] = label(tile, "", "small", wrap=True)
        panel = box(page, True, "runtime")
        label(panel, "Input requirements", "goal")
        self.check = label(panel, "", "small", wrap=True)
        label(page, "02   /   TRAINING METHODS", "group")
        methods = box(page)
        methods.set_homogeneous(True)
        for title, desc in [
            ("Full FP32", "CPU classifier"),
            ("LoRA", "No adapter trainer"),
            ("QLoRA", "No quantized trainer"),
        ]:
            tile = box(methods, True, "tile", True)
            label(tile, title, "goal")
            label(tile, desc, "small", wrap=True)
        label(page, "03   /   COMPUTE TARGETS", "group")
        workers = box(page)
        workers.set_homogeneous(True)
        for title, desc in [
            ("This laptop", "Local CPU"),
            ("P3", "Not connected"),
            ("DGX", "Not connected"),
        ]:
            tile = box(workers, True, "tile", True)
            label(tile, title, "goal")
            label(tile, desc, "small")
        label(
            page,
            "No remote transfer. Only verified command snapshots can open the local trainer.",
            "small",
            wrap=True,
        )
        actions = box(page)
        self.button(actions, "Back to cleaning", lambda: self.go("Cleaning"))
        self.button(actions, "View snapshots", lambda: self.go("Snapshots"))
        self.button(actions, "Create snapshot", self.seal, True)

    def lineage(self, page):
        top = box(page)
        label(top, "Snapshot registry", "brand", True)
        self.button(top, "Verify integrity", self.verify)
        self.button(top, "Open folder", self.folder)
        self.registry = table(
            page,
            [
                ("Version", 112),
                ("Source", 210),
                ("Rows", 70),
                ("SHA-256", 146),
                ("Size", 82),
            ],
            117,
        )
        self.registry.get_selection().connect(
            "changed", lambda *_: self.lab.safe(self.select_snapshot)
        )
        line = box(page, True, "tile")
        label(line, "Lineage & provenance", "goal")
        self.lineage_map = box(line, False, "runtime")
        self.lineage_map.set_homogeneous(False)
        self.nodes = []
        for title in ["01   /   SOURCE", "02   /   RECIPE", "03   /   SNAPSHOT"]:
            if self.nodes:
                label(self.lineage_map, " ──▶ ", "tag")
            node = box(self.lineage_map, True, "tile", True)
            label(node, title, "group")
            self.nodes.append(label(node, "—", "small", wrap=True))
        panel = box(page, True, "tile")
        label(panel, "Training handoff", "brand")
        self.hint = label(panel, "", "small", wrap=True)
        actions = box(panel)
        self.button(actions, "Review working data", lambda: self.go("Compatibility"))
        self.dispatch = self.button(
            actions, "Open in Training Studio", self.handoff, True
        )
        self.dispatch.set_sensitive(False)

    def folder(self):
        path = data.ROOT / "snapshots"
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(path)])

    def refresh_registry(self):
        self.snapshots = store.registry()
        model = self.registry.get_model()
        model.clear()
        for path in self.snapshots:
            try:
                import json
                import zipfile

                with zipfile.ZipFile(path) as archive:
                    meta = json.loads(archive.read("manifest.json"))
                name, size = meta["source"], str(meta["accepted"])
            except (ValueError, KeyError, OSError, zipfile.BadZipFile):
                name, size = "Unreadable", "—"
            model.append(
                [
                    time.strftime("%d %b %H:%M", time.localtime(path.stat().st_mtime)),
                    name,
                    size,
                    path.stem[:14],
                    f"{path.stat().st_size / 1024:.1f} KiB",
                ]
            )
        if self.snapshots:
            self.registry.set_cursor(0)
        else:
            self.hint.set_text(
                "Create a snapshot from Cleaning to preserve approved rows and media."
            )

    def seal(self):
        if not any(s == "Ready" for _, s in self.reviewed):
            raise ValueError("No eligible rows. Review the cleaning report first.")
        source = self.source
        recipe = {
            "trim": self.trim.get_active(),
            "dedupe": self.dedupe.get_active(),
            "columns": self.mapping_keys if self.mapped_source is not None else [],
        }
        reviewed = self.reviewed

        def done(path):
            self.refresh_registry()
            self.registry.set_cursor(self.snapshots.index(path))
            self.go("Snapshots")
            self.verify()

        self.lab.background(
            lambda: store.seal(source, reviewed, recipe),
            done,
            "Saving private snapshot…",
        )

    def select_snapshot(self):
        self.snapshot = None
        self.dispatch.set_sensitive(False)
        self.hint.set_text("Check the snapshot checksum before training.")
        for node in self.nodes:
            node.set_text("—")
        self.update()

    def verify(self):
        i = selected(self.registry)
        if i is None:
            raise ValueError("Select a snapshot.")
        path = self.snapshots[i]
        self.select_snapshot()

        def done(result):
            if selected(self.registry) != i:
                return
            meta, rows = result
            self.snapshot = path
            self.verified_meta = meta
            for w, value in zip(
                self.nodes,
                [
                    meta["source"],
                    f"{meta['input']} input → {len(rows)} kept\n"
                    + ("Deduplicate" if meta["recipe"]["dedupe"] else "Keep repeats"),
                    "✓ Verified\n" + path.stem[:14],
                ],
            ):
                w.set_text(value)
            ready = meta["kind"] == "intent" and self.lab.has_engine
            self.dispatch.set_sensitive(ready)
            self.hint.set_text(
                "Snapshot verified. Local CKE FP32 · 36 built-in examples plus this snapshot. Training starts only on request."
                if ready
                else "Snapshot verified. This dataset can be exported. No compatible local trainer is available."
            )
            self.update()
            self.lab.status.set_text("Snapshot integrity verified.")

        self.lab.background(
            lambda: store.inspect_snapshot(path), done, "Verifying snapshot…"
        )

    def handoff(self):
        if not self.snapshot:
            raise ValueError("Verify the snapshot first.")
        self.lab.use_snapshot(self.snapshot)
        self.lab.stack.set_visible_child_name("Train")

    def update(self):
        for k, w in self.counters.items():
            w.set_text(f"{len(list(data.ROOT.glob(k + '-*.json')))} saved")
        good = sum(s == "Ready" for _, s in self.reviewed)
        total = len(self.raw)
        kind = self.kind
        source = self.source
        snap = self.stack.get_visible_child_name() == "Snapshots"
        if snap and not self.snapshot:
            source = "Select and verify a snapshot"
            total = good = 0
        if snap and self.snapshot:
            kind = self.verified_meta["kind"]
            source = self.verified_meta["source"]
            total = self.verified_meta["input"]
            good = self.verified_meta["accepted"]
        fraction = good / total if total else 0
        self.health.set_text("Eligible rows" if total else "No rows")
        self.ring.queue_draw()
        self.gauge.set_fraction(fraction)
        self.details.set_text(
            f"{source}\n{good} eligible\n{total - good} excluded\n{store.FEATURES[kind]}\n\nLocal storage"
        )
        if snap:
            return
        self.compat_title.set_text(f"{source}    /    {good} eligible")
        for k, w in self.models.items():
            ctx = w.get_parent().get_style_context()
            (ctx.add_class if k == kind else ctx.remove_class)("matched")
            w.set_text(
                "Different format"
                if k != kind
                else "Ready"
                if good and k == "intent" and self.lab.has_engine
                else "Collect examples"
                if not good
                else "No trainer"
            )
        self.check.set_text(
            "Text + action   ·   Nine supported actions. Missing values, conflicting labels and reserved evaluation phrases are excluded."
            if kind == "intent"
            else store.FEATURES[kind]
            + "   ·   Approved media pairs can be exported. Fine-tuning is not connected."
        )
