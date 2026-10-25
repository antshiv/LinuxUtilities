import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "voice_agent_request.py"
sys.path.insert(0, str(SCRIPT.parent))
import voice_agent_request as request


class AgentRequestTest(unittest.TestCase):
    def test_empty_request_does_not_start_agent(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(SCRIPT.parent), "--text", " "],
            capture_output=True, text=True, timeout=3,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("1 to 500 characters", result.stderr)
        self.assertNotIn("Agent is working", result.stdout)

    def test_missing_project_does_not_start_agent(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", "/definitely/not/a/project", "--text", "hello"],
            capture_output=True, text=True, timeout=3,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Agent is working", result.stdout)

    def test_list_only_shows_saved_user_sessions_for_project(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            repo = base / "project"
            repo.mkdir()
            other = base / "other"
            other.mkdir()
            sessions = base / "codex" / "sessions" / "2026" / "10" / "21"
            sessions.mkdir(parents=True)
            ids = [f"123e4567-e89b-12d3-a456-42661417400{number}" for number in range(3)]
            for number, (cwd, source) in enumerate(((repo, "exec"), (other, "exec"), (repo, {"subagent": "test"}))):
                payload = {"type": "session_meta", "payload": {"id": ids[number],
                           "cwd": str(cwd), "source": source}}
                (sessions / f"rollout-{number}.jsonl").write_text(json.dumps(payload) + "\n")
            env = dict(os.environ, CODEX_HOME=str(base / "codex"))
            listed = subprocess.run(
                [sys.executable, str(SCRIPT), "--repo", str(repo), "--list"],
                env=env, capture_output=True, text=True, timeout=3,
            )
            self.assertEqual(listed.returncode, 0, listed.stderr)
            self.assertIn(ids[0], listed.stdout)
            self.assertNotIn(ids[1], listed.stdout)
            self.assertNotIn(ids[2], listed.stdout)

    def test_resume_rejects_session_from_another_project(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--repo", directory,
                 "--resume", "123e4567-e89b-12d3-a456-426614174000", "--text", "hello"],
                capture_output=True, text=True, timeout=3,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("saved session from this project", result.stderr)
            self.assertNotIn("Agent is working", result.stdout)

    def test_picker_chooses_exact_saved_session(self):
        session_id = "123e4567-e89b-12d3-a456-426614174000"
        sessions = [(1.0, session_id, "exec", "Example conversation")]
        with patch("builtins.input", return_value="1"):
            self.assertEqual(request.choose_session(sessions), session_id)
        with patch("builtins.input", return_value=""):
            self.assertIsNone(request.choose_session(sessions))

    def test_session_titles_do_not_display_control_codes_or_keys(self):
        title = request.clean_title("Check\x1b[31m antsand_dev_abcdefghijklmnopqrstuv")
        self.assertNotIn("\x1b", title)
        self.assertNotIn("abcdefghijkl", title)
        self.assertIn("[redacted key]", title)


if __name__ == "__main__":
    unittest.main()
