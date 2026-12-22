import importlib.util
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "voice_terminator_targets",
    Path(__file__).resolve().parents[1] / "scripts" / "voice_terminator_targets.py",
)
targets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(targets)


class TerminatorTargetsTest(unittest.TestCase):
    def test_detached_split_does_not_hide_other_windows(self):
        import dbus
        from unittest.mock import Mock
        service = "net.tenshu.Terminator2"
        bus = Mock()
        bus.list_names.return_value = [service]
        api = Mock()
        api.get_terminals.return_value = ["first", "detached", "last"]
        error = dbus.DBusException("HPaned has no uuid",
                                   name="org.freedesktop.DBus.Python.AttributeError")
        api.get_window.side_effect = ["window-a", error, "window-b"]
        api.get_window_title.return_value = "Terminal"
        api.get_tab_title.return_value = ""
        with patch.object(dbus, "SessionBus", return_value=bus), patch.object(dbus, "Interface", return_value=api):
            self.assertEqual(targets.discover_terminals(), [
                ("window-a", "first", "Terminal", ""),
                ("window-b", "last", "Terminal", ""),
            ])
            api.get_window.side_effect = dbus.DBusException(name="org.freedesktop.DBus.Error.NoReply")
            with self.assertRaises(dbus.DBusException):
                targets.discover_terminals()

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

    def test_focused_window_lists_numbered_shells_and_verified_agents(self):
        terminals = [
            ("window-b", "pane-b2", "Same title", ""),
            ("window-a", "pane-a1", "Elsewhere", ""),
            ("window-b", "pane-b1", "Same title", ""),
        ]
        output = io.StringIO()
        with patch.object(sys, "argv", ["voice_terminator_targets.py", "--focused-window"]), \
                patch.object(targets, "focused_window_terminals", return_value=(terminals, "pane-b2")), \
                patch.object(targets, "local_agent_panes", return_value={"pane-b1": "Codex"}), \
                contextlib.redirect_stdout(output):
            self.assertEqual(targets.main(), 0)
        self.assertEqual(output.getvalue().splitlines(), [
            "Window 2; current title: Same title",
            "Window 2, shell 1: Same title [agent: Codex]",
            "Window 2, shell 2 (current): Same title [agent: not verified locally]",
            "Use --scan-titles to read existing pane headers; it briefly cycles panes and restores focus.",
        ])

    def test_focused_window_rejects_missing_pane(self):
        with self.assertRaisesRegex(RuntimeError, "no longer available"):
            targets.focused_window_rows([("window-a", "pane-a", "Title", "")], "gone")

    def test_scanned_pane_headers_replace_repeated_prompt_titles(self):
        terminals = [
            ("window-a", "pane-2", "Same prompt", ""),
            ("window-a", "pane-1", "Same prompt", ""),
        ]
        output = io.StringIO()
        with patch.object(sys, "argv", ["voice_terminator_targets.py", "--focused-window", "--scan-titles"]), \
                patch.object(targets, "focused_window_terminals", return_value=(terminals, "pane-2")), \
                patch.object(targets, "existing_pane_titles", return_value={"pane-1": "Main controller",
                                                                       "pane-2": "Qwen presentation"}), \
                patch.object(targets, "local_agent_panes", return_value={"pane-2": "Qwen"}), \
                contextlib.redirect_stdout(output):
            self.assertEqual(targets.main(), 0)
        self.assertEqual(output.getvalue().splitlines(), [
            "Window 1, shell 1: Main controller [agent: not verified locally]",
            "Window 1, shell 2 (current): Qwen presentation [agent: Qwen]",
        ])

    def test_agent_detection_uses_local_tty_not_title(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            def process(pid, name, tty, command=b"", environment=b""):
                entry = root / str(pid)
                (entry / "fd").mkdir(parents=True)
                (entry / "comm").write_text(name)
                (entry / "cmdline").write_bytes(command)
                (entry / "environ").write_bytes(environment)
                os.symlink(tty, entry / "fd/0")

            process(1, "bash", "/dev/pts/3",
                    environment=b"TERMINATOR_UUID=urn:uuid:pane-a\0")
            process(2, "node", "/dev/pts/3",
                    command=b"node\0/home/u/.local/lib/qwen-code/lib/cli.js\0")
            process(3, "bash", "/dev/pts/4",
                    environment=b"TERMINATOR_UUID=urn:uuid:pane-b\0")
            process(4, "node", "/dev/pts/5",
                    command=b"node\0/home/u/.local/lib/qwen-code/lib/cli.js\0")
            self.assertEqual(targets.local_agent_panes(root),
                             {"urn:uuid:pane-a": "Qwen"})

    def test_native_copilot_with_generic_thread_name_and_replaced_binary(self):
        pane = "urn:uuid:copilot-pane"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for pid, name in [(1, "bash"), (2, "MainThread")]:
                entry = root / str(pid)
                (entry / "fd").mkdir(parents=True)
                (entry / "fd/0").symlink_to("/dev/pts/8")
                (entry / "comm").write_text(name)
                (entry / "environ").write_bytes(f"TERMINATOR_UUID={pane}\0".encode())
            app = root / "2"
            (app / "cwd").symlink_to(root)
            (app / "exe").symlink_to("/home/example/.local/bin/copilot (deleted)")
            (app / "stat").write_text("2 (MainThread) S 1 2 1 100 2")
            self.assertEqual(targets.local_agent_panes(root), {pane: "Copilot"})
            self.assertEqual(targets.local_agent_workspace(pane, root, foreground=True), root)
            (app / "stat").write_text("2 (MainThread) S 1 2 1 100 1")
            self.assertIsNone(targets.local_agent_workspace(pane, root, foreground=True))
            (app / "exe").unlink()
            (app / "exe").symlink_to("/usr/bin/unrelated")
            self.assertEqual(targets.local_agent_panes(root), {})

    def test_agent_classification_is_narrow(self):
        self.assertEqual(targets.agent_kind(["node", "/usr/bin/codex"], "node"), "Codex")
        self.assertEqual(targets.agent_kind(["/bin/codex"], "codex"), "Codex")
        self.assertIsNone(targets.agent_kind(["node", "/tmp/codex-notes.js"], "node"))
        self.assertIsNone(targets.agent_kind(["ssh", "p3", "codex"], "ssh"))

    def test_workspace_requires_one_local_agent_on_exact_pane(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = root / "project"
            workspace.mkdir()

            def process(pid, name, tty, command=b"", environment=b"", cwd=None):
                entry = root / str(pid)
                (entry / "fd").mkdir(parents=True)
                (entry / "comm").write_text(name)
                (entry / "cmdline").write_bytes(command)
                (entry / "environ").write_bytes(environment)
                os.symlink(tty, entry / "fd/0")
                if cwd:
                    os.symlink(cwd, entry / "cwd")

            process(1, "bash", "/dev/pts/3",
                    environment=b"TERMINATOR_UUID=urn:uuid:pane-a\0")
            process(2, "codex", "/dev/pts/3", command=b"/bin/codex\0", cwd=workspace)
            process(3, "codex", "/dev/pts/4", command=b"/bin/codex\0", cwd=root)
            self.assertEqual(targets.local_agent_workspace("urn:uuid:pane-a", root), workspace)
            self.assertIsNone(targets.local_agent_workspace("urn:uuid:missing", root))
            process(5, "node", "/dev/pts/3", command=b"node\0/bin/codex\0", cwd=workspace)
            for pid in (2,5):
                (root/str(pid)/"stat").write_text(f"{pid} (agent) S 1 5 5 17 5 " + "0 "*13 + str(100+pid))
            identity = targets.local_agent_workspace("urn:uuid:pane-a", root, foreground=True, identity=True)
            self.assertIsNotNone(identity)
            self.assertEqual(identity[-1], {("5", "105"), ("2", "102")})
            (root/"2"/"stat").write_text("2 (agent) S 1 5 5 17 5 " + "0 "*13 + "300")
            self.assertNotEqual(identity, targets.local_agent_workspace("urn:uuid:pane-a", root, foreground=True, identity=True))
            process(4, "codex", "/dev/pts/3", command=b"/bin/codex\0", cwd=root)
            self.assertIsNone(targets.local_agent_workspace("urn:uuid:pane-a", root))


if __name__ == "__main__":
    unittest.main()
