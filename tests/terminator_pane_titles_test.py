import importlib.util
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "terminator_pane_titles",
    Path(__file__).resolve().parents[1] / "scripts" / "terminator_pane_titles.py",
)
titles = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(titles)


class FakeApi:
    def __init__(self):
        self.panes = ["pane-1", "pane-2", "pane-3"]
        self.index = 0

    def get_focused_terminal(self):
        return self.panes[self.index]

    def get_window(self, pane):
        return "window-a"


class PaneTitleTest(unittest.TestCase):
    def scan(self, api, title_reader):
        def run(*command):
            if command[0] == "xdotool":
                api.index = (api.index + 1) % len(api.panes)
            return ""

        with patch.dict(os.environ, {"TERMINATOR_UUID": "pane-1"}), \
                patch("terminatorlib.config.Config", return_value={"keybindings": {"cycle_next": "<Control>Tab"}}), \
                patch.object(titles, "_active_terminator_window", return_value=123), \
                patch.object(titles, "_run", side_effect=run), \
                patch.object(titles.time, "sleep"), \
                patch.object(titles, "focused_pane_title", side_effect=title_reader):
            return titles.scan_pane_titles(api, "window-a", api.panes, "pane-1")

    def test_reads_each_header_and_restores_original_pane(self):
        api = FakeApi()
        result = self.scan(api, lambda: {"pane-1": "Main controller",
                                         "pane-2": "Qwen presentation",
                                         "pane-3": "Research Codex"}[api.get_focused_terminal()])
        self.assertEqual(result, {
            "pane-1": "Main controller",
            "pane-2": "Qwen presentation",
            "pane-3": "Research Codex",
        })
        self.assertEqual(api.get_focused_terminal(), "pane-1")

    def test_failed_header_read_restores_original_pane(self):
        api = FakeApi()
        def title_reader():
            if api.get_focused_terminal() == "pane-2":
                raise titles.PaneTitleError("Accessibility header unavailable")
            return "Main controller"
        with self.assertRaisesRegex(titles.PaneTitleError, "header unavailable"):
            self.scan(api, title_reader)
        self.assertEqual(api.get_focused_terminal(), "pane-1")

    def test_requires_invoking_pane_identity(self):
        api = FakeApi()
        with patch.dict(os.environ, {"TERMINATOR_UUID": "other"}), \
                patch("terminatorlib.config.Config", return_value={"keybindings": {"cycle_next": "<Control>Tab"}}), \
                patch.object(titles, "_active_terminator_window", return_value=123):
            with self.assertRaisesRegex(titles.PaneTitleError, "inside the target"):
                titles.scan_pane_titles(api, "window-a", api.panes, "pane-1")


if __name__ == "__main__":
    unittest.main()
