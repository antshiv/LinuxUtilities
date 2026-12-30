"""Dataset views shared by the AI Lab dashboard and training workflow."""

import math
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "3.0")
import ai_lab_data as data
import dataset_store as store
from gi.repository import GLib, Gtk, Pango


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
        self.catalog_pool = ThreadPoolExecutor(max_workers=2)
        self.pending_search = None
        self.provider = Gtk.Stack()
        self.notices = {}
        for source in ["Personal datasets", "Hugging Face", "Kaggle"]:
            notice = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            notice.get_style_context().add_class("small")
            self.notices[source] = notice
            self.provider.add_titled(
                notice, source, "Personal" if source == "Personal datasets" else source
            )
        self.notices["Personal datasets"].set_text(
            "Local collections   ·   Choose Hugging Face or Kaggle to browse public metadata."
        )
        picker = add(page, Gtk.StackSwitcher(homogeneous=True))
        picker.set_halign(Gtk.Align.CENTER)
        picker.set_stack(self.provider)
        self.filters = box(page)
        self.goal = combo(self.filters, store.GOALS)
        self.method = combo(self.filters, ["Any method"])
        self.order = combo(self.filters, store.SORTS)
        self.goal.set_tooltip_text(
            "Choose a training goal to narrow the provider search"
        )
        self.method.set_tooltip_text(
            "Plan a training method. Methods share the same input format."
        )
        self.order.set_tooltip_text("Sort results at the provider")
        self.resetting = False
        self.goal.connect("changed", lambda *_: self.lab.safe(self.change_goal))
        self.method.connect("changed", lambda *_: self.lab.safe(self.update_guide))
        self.order.connect("changed", lambda *_: self.lab.safe(self.refilter))
        self.button(self.filters, "Reset", self.reset_filters)
        self.plan_button = self.button(self.filters, "Plan", self.plan_dialog)
        self.plan_button.set_tooltip_text(
            "Review requirements and save a local training plan"
        )
        self.filters.show_all()
        self.filters.set_no_show_all(True)
        self.filters.hide()
        row = box(page)
        self.query = add(row, Gtk.SearchEntry(), True)
        self.query.set_placeholder_text("Find a collection")
        self.query.connect("activate", lambda *_: self.lab.safe(self.search))
        self.search_button = self.button(row, "Search", self.search)
        self.search_button.set_no_show_all(True)
        self.kinds = ["intent", "dictation", "ocr", "voice"]
        self.task_filter = combo(
            row, ["All collections", *(store.NAMES[k] for k in self.kinds)]
        )
        self.task_filter.connect("changed", lambda *_: self.lab.safe(self.filter_local))
        self.query.connect(
            "search-changed", lambda *_: self.lab.safe(self.filter_local)
        )
        add(page, self.provider)
        self.catalog = add(page, Gtk.Stack(), True)
        self.catalog.set_homogeneous(False)
        self.cards = Gtk.Grid(
            column_spacing=10, row_spacing=10, column_homogeneous=True
        )
        self.catalog.add_named(self.cards, "local")
        self.counters = {}
        self.tiles = {}
        self.revision = 0
        for i, kind in enumerate(self.kinds):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            tile.get_style_context().add_class("tile")
            self.tiles[kind] = tile
            tile.get_style_context().add_class("collection")
            tile.get_style_context().add_class(kind)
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
            label(
                tile,
                store.FEATURES[kind]
                + "   ·   "
                + {
                    "intent": "OS automation",
                    "dictation": "Speech corrections",
                    "voice": "Voice recordings",
                    "ocr": "Invoices and receipts",
                }[kind],
                "small",
                True,
            )
            line = box(tile)
            self.button(line, "Preview rows", lambda k=kind: self.local(k))
            label(line, "", grow=True)
            self.button(
                line, "Open collection", lambda k=kind: self.lab.route(k)
            ).get_style_context().add_class("open")
        self.no_match = Gtk.Label(
            label="No matching collections. Clear the search or change the filter."
        )
        self.catalog.add_named(self.no_match, "none")
        self.remote = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.catalog.add_named(self.remote, "remote")
        self.guide = label(self.remote, "", "goal", True)
        self.remote.set_child_packing(self.guide, False, True, 0, Gtk.PackType.START)
        self.hits = table(
            self.remote,
            [("Downloads", 106), ("Dataset", 230), ("License", 144), ("Updated", 108)],
            122,
        )
        self.metadata = label(self.remote, "", "small", wrap=True)
        self.metadata.set_lines(2)
        self.metadata.set_ellipsize(Pango.EllipsizeMode.END)
        self.hits.get_selection().connect("changed", self.describe)
        buttons = box(self.remote)
        self.preview_button = self.button(
            buttons, "Preview public sample", self.preview_remote, True
        )
        self.preview_button.set_tooltip_text(
            "Hugging Face fetches up to 20 training rows. Kaggle downloads one compatible file up to 8 MiB."
        )
        self.open_button = self.button(buttons, "Open source", self.open_source)
        label(buttons, "", grow=True)
        self.more_button = self.button(buttons, "Load more", lambda: self.search(True))
        self.provider.connect(
            "notify::visible-child-name", lambda *_: self.lab.safe(self.change_source)
        )
        self.sample = box(page, True, grow=True)
        bar = box(self.sample)
        self.title = label(bar, "", "goal", True)
        self.clean_button = self.button(
            bar, "Open cleaning workbench", lambda: self.go("Cleaning"), True
        )
        self.back_button = self.button(bar, "Back to results", self.clear_sample)
        self.back_button.set_no_show_all(True)
        self.preview_stack = add(self.sample, Gtk.Stack(), True)
        self.preview_stack.set_homogeneous(False)
        table_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.preview_stack.add_named(table_box, "rows")
        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        empty.get_style_context().add_class("tile")
        empty.get_style_context().add_class("empty-preview")
        self.preview_stack.add_named(empty, "empty")
        content = box(empty, True, grow=True, gap=6)
        content.set_valign(Gtk.Align.CENTER)
        content.set_halign(Gtk.Align.CENTER)
        self.empty_title = label(content, "", "goal")
        self.empty_title.set_xalign(0.5)
        self.empty_hint = label(content, "", "small")
        self.empty_hint.set_xalign(0.5)
        choices = box(content)
        choices.set_halign(Gtk.Align.CENTER)
        self.button(
            choices, "Import local file", self.import_file
        ).get_style_context().add_class("launch")
        self.example = self.button(choices, "Load sample data", self.try_example)
        self.preview = table(
            table_box,
            [("Row", 55), ("Text", 290), ("Action / original", 160), ("Status", 128)],
            116,
        )
        self.mapping = box(self.sample, False, "tile")
        self.mapping.set_no_show_all(True)
        self.columns = []
        for caption in ["Text", "Action"]:
            label(self.mapping, caption)
            self.columns.append(combo(self.mapping, []))
        self.button(self.mapping, "Map columns", self.apply_mapping)

    def try_example(self):
        if self.kind == "intent":
            rows = [
                {"text": phrase, "action": action}
                for phrase, action in [
                    ("Start a fresh shell here", "shell"),
                    ("Switch to window eight", "window"),
                    ("Show the newest update", "summary"),
                    ("Start a fresh shell here", "shell"),
                    ("", "tabs"),
                    ("Change brightness", "brightness"),
                ]
            ]
            self.stage(rows, "Demo commands")
            self.apply_mapping()
            self.mapping.hide()
            self.go("Discovery")
            self.lab.status.set_text(
                "Demo only · Review excluded rows in Cleaning. Your library is unchanged."
            )
        else:
            self.lab.route(
                {"ocr": "OCR images", "voice": "My voice", "dictation": "Dictation"}[
                    self.kind
                ]
            )

    def filter_local(self):
        if self.provider.get_visible_child_name() != "Personal datasets":
            return
        q = self.query.get_text().strip().casefold()
        active = self.task_filter.get_active()
        matches = []
        for i, kind in enumerate(self.kinds, 1):
            match = (
                not active or active == i
            ) and q in f"{kind} {store.NAMES[kind]} {store.FEATURES[kind]}".casefold()
            self.tiles[kind].set_visible(match)
            if match:
                matches.append(kind)
        self.catalog.set_visible_child_name("local" if matches else "none")
        if not self.mapped_source:
            self.sample.set_visible(bool(matches))
            if matches and self.kind not in matches:
                self.local(matches[0])
        return matches

    def clear_sample(self):
        self.revision += 1
        self.raw = []
        self.mapped_source = None
        self.mapping.hide()
        self.sample.hide()
        self.sample.set_no_show_all(True)
        self.back_button.hide()
        if self.results:
            self.notices[self.provider.get_visible_child_name()].set_text(
                f"{len(self.results)} datasets   ·   Metadata only · verify fit before training."
            )
        self.catalog.set_no_show_all(False)
        self.catalog.show()
        self.clean_button.show()
        self.source = "Choose a public sample"
        self.recompute()
        self.update_guide()

    def refilter(self):
        if not self.resetting:
            self.search()

    def change_goal(self):
        self.method.remove_all()
        for method in store.GOALS[self.goal.get_active_text()][3]:
            self.method.append_text(method)
        self.method.set_active(0)
        self.refilter()

    def reset_filters(self):
        self.resetting = True
        try:
            self.query.set_text("")
            self.goal.set_active(0)
            self.order.set_active(0)
        finally:
            self.resetting = False
        self.search()

    def plan(self):
        index = selected(self.hits)
        ref = self.results[index]["ref"] if index is not None else ""
        return store.training_plan(
            self.provider.get_visible_child_name(),
            ref,
            self.goal.get_active_text(),
            self.method.get_active_text(),
            getattr(self.lab, "has_engine", False),
            self.mapped_source,
        )

    def update_guide(self):
        if not self.method.get_active_text():
            return
        plan = self.plan()
        self.plan_button.set_sensitive(
            bool(plan["dataset"]) and self.goal.get_active() > 0
        )
        if not self.goal.get_active():
            self.guide.set_text("Choose a training goal to see input requirements")
        else:
            self.guide.set_text(
                plan["requirements"].split(" (")[0] + "   ·   " + plan["assessment"]
            )
        self.guide.set_tooltip_text(self.guide.get_text())
        if self.back_button.get_visible():
            self.notices[plan["provider"]].set_text(self.guide.get_text())

    def plan_dialog(self):
        plan = self.plan()
        dialog = Gtk.MessageDialog(
            transient_for=self.lab,
            modal=True,
            text=plan["goal"] + "   /   " + plan["method"],
        )
        fields = (
            ", ".join(plan["sample_columns"])[:260]
            or "Preview a sample to inspect columns"
        )
        dialog.format_secondary_text(
            f"{plan['provider']}    {plan['dataset']}\n\n{plan['requirements']}\n\n"
            f"Sample fields · {fields}\n\n{plan['assessment']}\n\n"
            "Provider tags and keywords suggest candidates. Check the schema and license. "
            "Saving stores metadata locally without sample rows or a training job."
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save plan", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            path = store.save_plan(plan)
            self.lab.status.set_text(f"Plan saved · {path}")

    def describe(self, *_):
        index = selected(self.hits)
        for control in (self.open_button, self.preview_button):
            control.set_sensitive(index is not None)
        text = ""
        if index is not None:
            row = self.results[index]
            text = "   ·   ".join(
                filter(None, (row["ref"], row["license"], row["details"]))
            )
        self.metadata.set_text(text)
        self.metadata.set_tooltip_text(text)
        self.update_guide()
        self.update()

    def change_source(self):
        if self.pending_search:
            self.pending_search.cancel()
            self.pending_search = None
        self.query.set_text("")
        remote = self.provider.get_visible_child_name() != "Personal datasets"
        self.revision += 1
        self.lab.status.set_text(
            f"Online catalog · Searches go to {self.provider.get_visible_child_name()}. No personal rows are sent."
            if remote
            else "Local collections · No network requests"
        )
        self.filters.set_visible(remote)
        self.task_filter.set_visible(not remote)
        self.search_button.set_visible(remote)
        self.catalog.set_no_show_all(False)
        self.catalog.show()
        self.back_button.hide()
        self.clean_button.show()
        self.catalog.set_visible_child_name("remote" if remote else "local")
        self.query.set_placeholder_text(
            "Search provider or leave blank for popular datasets"
            if remote
            else "Find a collection"
        )
        self.hits.get_model().clear()
        self.results = []
        self.sample.set_no_show_all(remote)
        self.sample.set_visible(not remote)
        if not remote:
            self.local(self.kind)
            self.filter_local()
        else:
            self.search()

    def search(self, more=False):
        provider = self.provider.get_visible_child_name()
        q = self.query.get_text().strip()
        if provider == "Personal datasets":
            matches = self.filter_local()
            if matches:
                self.local(matches[0])
            return

        if self.pending_search:
            self.pending_search.cancel()
        if not more:
            self.clear_sample()
            self.hits.get_model().clear()
            self.results = []
            self.next_page = None
            self.catalog_query = q
            self.describe()
        notice = self.notices[provider]
        notice.set_text(f"Loading {provider} metadata…")
        self.more_button.set_sensitive(False)

        def finish(future):
            if future is not self.pending_search:
                return False
            self.pending_search = None
            try:
                rows, self.next_page = future.result()
            except Exception as error:  # noqa: BLE001 - report provider failures in the catalog
                notice.set_text(f"Could not load {provider}. Retry Search. {error}")
                self.more_button.set_sensitive(bool(self.next_page))
                return False
            model = self.hits.get_model()
            known = {row["ref"] for row in self.results}
            for row in rows:
                if row["ref"] not in known:
                    known.add(row["ref"])
                    self.results.append(row)
                    model.append(
                        [row["downloads"], row["title"], row["license"], row["updated"]]
                    )
            if self.results and not more:
                self.hits.set_cursor(0)
            self.more_button.set_sensitive(bool(self.next_page))
            if self.results:
                topic = self.catalog_query or self.order.get_active_text()
                notice.set_text(
                    f"{topic}   ·   {len(self.results)} datasets   ·   Metadata only · verify fit before training."
                )
            else:
                notice.set_text(
                    "No matches. Try a broader keyword or reset the filters."
                )
            return False

        self.pending_search = self.catalog_pool.submit(
            store.search,
            provider,
            self.catalog_query,
            self.next_page,
            self.goal.get_active_text(),
            self.order.get_active_text(),
        )
        self.pending_search.add_done_callback(lambda f: GLib.idle_add(finish, f))

    def remote_selection(self):
        idx = selected(self.hits)
        if idx is None:
            raise ValueError("Select a public dataset first.")
        return self.provider.get_visible_child_name(), self.results[idx]["ref"]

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

        revision = self.revision

        def done(pair):
            if (
                revision == self.revision
                and provider == self.provider.get_visible_child_name()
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
            self.provider.set_visible_child_name("Personal datasets")
            self.go("Discovery")
            self.stage(rows, path.name)

    def stage(self, rows, source):
        if not rows or not isinstance(rows[0], dict):
            raise ValueError("No sample rows available.")
        self.sample.set_no_show_all(False)
        self.sample.show_all()
        public = self.provider.get_visible_child_name() != "Personal datasets"
        planning = public and self.method.get_active_text() not in (
            "Any method",
            "CKE FP32",
        )
        if public:
            self.catalog.hide()
            self.catalog.set_no_show_all(True)
            self.back_button.show()
        self.clean_button.set_visible(not planning)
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
        if planning:
            self.mapping.hide()
        else:
            self.mapping.set_no_show_all(False)
            self.mapping.show_all()
            self.mapping.set_no_show_all(True)
        self.recompute()
        model = self.preview.get_model()
        for i, row in enumerate(rows[:100]):
            model.append([str(i + 1), str(row)[:500], "", "Unmapped"])
        self.title.set_text(f"{len(rows)} rows · {source}")
        if public:
            self.update_guide()
        if planning:
            self.notices[self.provider.get_visible_child_name()].set_text(
                self.guide.get_text()
            )
            self.lab.status.set_text("View sample columns and save a draft with Plan.")
            return
        self.lab.status.set_text(
            "Map a phrase and a desktop action to import this sample."
        )

    def apply_mapping(self):
        text, action = [w.get_active_text() for w in self.columns]
        if not self.mapped_source or not text or not action:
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
        empty = not self.raw and self.mapped_source is None
        self.preview_stack.set_visible_child_name("empty" if empty else "rows")
        self.clean_button.set_sensitive(bool(self.raw))
        for kind, tile in self.tiles.items():
            ctx = tile.get_style_context()
            (
                ctx.add_class
                if kind == self.kind and self.mapped_source is None
                else ctx.remove_class
            )("selected")
        if empty:
            self.empty_title.set_text("No approved examples yet")
            self.empty_hint.set_text(
                "Try a demo or import commands to explore the workflow."
                if self.kind == "intent"
                else "Review and approve an example to see it here."
            )
            self.example.set_label(
                {
                    "intent": "Load sample data",
                    "ocr": "Open OCR Studio",
                    "dictation": "Review speech",
                    "voice": "Open voice studio",
                }[self.kind]
            )
        self.title.set_text(
            self.source
            + ("   /   Row preview" if empty else f"   /   {len(self.raw)} rows")
        )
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
            if selected(self.registry) != i or self.snapshots[i] != path:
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
        if not self.snapshot or not self.dispatch.get_sensitive():
            raise ValueError("Verify a compatible command snapshot first.")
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
        browsing = (
            self.stack.get_visible_child_name() == "Discovery"
            and self.provider.get_visible_child_name() != "Personal datasets"
        )
        for widget in (self.ring, self.gauge, self.health):
            widget.set_no_show_all(browsing)
            widget.set_visible(not browsing)
        self.details.set_lines(11 if browsing else -1)
        self.details.set_ellipsize(
            Pango.EllipsizeMode.END if browsing else Pango.EllipsizeMode.NONE
        )
        if browsing:
            index = selected(self.hits)
            if index is None:
                self.details.set_text("Select a public dataset to see its metadata.")
            else:
                row = self.results[index]
                self.details.set_text(
                    f"{row['ref']}\n\n{row['downloads']} downloads\nUpdated {row['updated']}\n{row['license']}\n\n{row['details']}"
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
