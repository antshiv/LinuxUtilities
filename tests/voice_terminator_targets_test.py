import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location(
    "voice_terminator_targets",
    Path(__file__).resolve().parents[1] / "scripts" / "voice_terminator_targets.py",
)
targets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(targets)


class TerminatorTargetsTest(unittest.TestCase):
    def test_numbering_is_stable_for_one_snapshot(self):
        labels = targets.label_terminals([
            ("window-b", "shell-2", "Window B", ""),
            ("window-a", "shell-1", "Window A", "Tab A"),
            ("window-b", "shell-1", "Window B", ""),
        ])
        self.assertEqual(labels, [
            "Window 1, shell 1: Tab A",
            "Window 2, shell 1: Window B",
            "Window 2, shell 2: Window B",
        ])

    def test_titles_do_not_inject_new_lines(self):
        self.assertEqual(targets.clean_title("hello\nworld\x00"), "hello world")
        self.assertEqual(targets.clean_title(""), "Untitled shell")

    def test_rows_keep_stable_terminal_identity(self):
        rows = targets.terminal_rows([
            ("window-b", "shell-2", "Window B", ""),
            ("window-b", "shell-1", "Window B", "Editor"),
        ])
        self.assertEqual(rows, [
            ("window-b", "shell-1", "Window 1", "Shell 1: Editor"),
            ("window-b", "shell-2", "Window 1", "Shell 2: Window B"),
        ])


if __name__ == "__main__":
    unittest.main()
