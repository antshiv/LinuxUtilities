#!/usr/bin/env python3
"""Contract tests for the bounded voice-agent integration."""

import importlib.util
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/voice_agent.py"
SPEC = importlib.util.spec_from_file_location("voice_agent", SCRIPT)
voice_agent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(voice_agent)


class VoiceAgentTest(unittest.TestCase):
    def test_errors_are_logged_privately(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            voice_agent.log_voice_error("transcription", voice_agent.VoiceError("worker failed"))
            path = Path(tmp) / ".local/state/linuxutilities/voice_agent.log"
            self.assertIn("transcription: VoiceError: worker failed", path.read_text())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_gamepad_button_events_ignore_axes_and_initial_state(self):
        event = lambda value, kind, number: struct.pack("=IhBB", 0, value, kind, number)
        self.assertIsNone(voice_agent.gamepad_button_event(event(1, 2, 1)))
        self.assertIsNone(voice_agent.gamepad_button_event(event(1, 0x81, 1)))
        self.assertEqual(voice_agent.gamepad_button_event(event(1, 1, 1)), (1, 1))
        self.assertEqual(voice_agent.gamepad_button_event(event(0, 1, 1)), (1, 0))

    def test_gamepad_wait_requires_selected_button_and_fails_on_disconnect(self):
        reader, writer = os.pipe()
        try:
            os.write(writer, struct.pack("=IhBB", 0, 1, 1, 2))
            os.write(writer, struct.pack("=IhBB", 0, 1, 1, 3))
            voice_agent.wait_for_gamepad_button(reader, 3, 1, 0.1)
            os.close(writer)
            writer = -1
            with self.assertRaisesRegex(voice_agent.VoiceError, "disconnected"):
                voice_agent.wait_for_gamepad_button(reader, 3, 0, 0.1)
        finally:
            os.close(reader)
            if writer >= 0:
                os.close(writer)

    def test_gamepad_confirmation_requires_new_press(self):
        event = lambda value: struct.pack("=IhBB", 0, value, 1, 2)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events"
            path.write_bytes(event(0) + event(1))
            with patch.object(voice_agent.select, "select", side_effect=lambda read, *_: ([read[0]], [], [])):
                self.assertTrue(voice_agent.confirm_gamepad_request(path, 2, 0.5))

    def test_thread_id_ignores_other_events(self):
        thread = "123e4567-e89b-12d3-a456-426614174000"
        events = "not json\n" + json.dumps({"type": "item.completed", "thread_id": "wrong"})
        events += "\n" + json.dumps({"type": "thread.started", "thread_id": thread})
        self.assertEqual(voice_agent.parse_thread_id(events), thread)

    def test_spoken_summary_omits_code_and_limits_length(self):
        text = "Summary.\n```bash\nrm -rf /tmp/example\n```\n" + "useful words " * 200
        spoken = voice_agent.spoken_summary(text)
        self.assertNotIn("rm -rf", spoken)
        self.assertIn("Code example omitted", spoken)
        self.assertLessEqual(len(spoken), voice_agent.MAX_SPOKEN_CHARS + 40)

    def test_transcript_requires_decoder_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            runner = base / "version/v8/scripts/run_whisper_v8.py"
            runner.parent.mkdir(parents=True)
            runner.touch()
            python = base / ".venv/bin/python"
            python.parent.mkdir(parents=True)
            python.touch()
            (base / "run/encoder").mkdir(parents=True)
            (base / "run/decoder").mkdir(parents=True)
            report = base / "report.json"

            def fake_run(argv, **_):
                self.assertEqual(argv[:3], [str(python), str(runner), "run"])
                self.assertIn("--encoder-run-dir", argv)
                self.assertIn("--decoder-run-dir", argv)
                report.write_text(json.dumps({"decoder": {"transcript_text": "  hello  "}}))

            with patch.object(voice_agent, "run_checked", side_effect=fake_run):
                self.assertEqual(voice_agent.transcribe(base / "input.wav", report, base,
                                                        "hf://openai/whisper-base", base / "run"), "hello")
            report.write_text("{}")
            with patch.object(voice_agent, "run_checked"):
                with self.assertRaises(voice_agent.VoiceError):
                    voice_agent.transcribe(base / "input.wav", report, base,
                                           "hf://openai/whisper-base", base / "run")

    def test_agent_final_answer_and_session_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            answer = base / "answer.txt"
            thread = "123e4567-e89b-12d3-a456-426614174000"
            calls = []

            def fake_run(argv, **kwargs):
                calls.append(argv)
                self.assertEqual(kwargs["input_text"], "What changed?")
                answer.write_text("Only the final answer.")
                return json.dumps({"type": "thread.started", "thread_id": thread})

            with patch.object(voice_agent, "run_checked", side_effect=fake_run):
                result, session = voice_agent.ask_agent("What changed?", base, answer, None)
                self.assertEqual((result, session), ("Only the final answer.", thread))
                voice_agent.ask_agent("What changed?", base, answer, session)
            self.assertIn("read-only", calls[0])
            self.assertEqual(calls[1][2], "resume")
            self.assertNotIn("workspace-write", calls[1])

    def test_agent_missing_final_answer_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            answer = base / "answer.txt"
            answer.write_text("stale prior answer")
            with patch.object(voice_agent, "run_checked", return_value=""):
                with self.assertRaisesRegex(voice_agent.VoiceError, "final-answer"):
                    voice_agent.ask_agent("new request", base, answer, None)
            self.assertFalse(answer.exists())

    def test_typed_fallback_needs_no_microphone_or_cke(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(sys, "argv", ["voice_agent.py", "--repo", tmp, "--typed", "--once"]), \
                 patch("builtins.input", side_effect=["What changed?", ""]), \
                 patch.object(voice_agent, "speak") as spoken, \
                 patch.object(voice_agent, "stop_speech"), \
                 patch.object(voice_agent, "ask_agent", return_value=("Nothing changed.", None)), \
                 patch.object(voice_agent, "record_audio") as recorder, \
                 patch.object(voice_agent, "transcribe") as transcriber:
                self.assertEqual(voice_agent.main(), 0)
                recorder.assert_not_called()
                transcriber.assert_not_called()
                self.assertTrue(any("I heard: What changed?" in call.args[0]
                                    for call in spoken.call_args_list))


if __name__ == "__main__":
    unittest.main()
