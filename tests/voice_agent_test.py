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
import wave
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/voice_agent.py"
SPEC = importlib.util.spec_from_file_location("voice_agent", SCRIPT)
voice_agent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(voice_agent)


class VoiceAgentTest(unittest.TestCase):
    def test_technical_names_preserve_literal_and_ambiguous_text(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, XDG_CONFIG_HOME=root):
            normalize = voice_agent.technical_dictation
            self.assertEqual(normalize("whisper base, sea kernel engine, c k e, get hub, prs, quantization"),
                             "Whisper Base, C-Kernel-Engine, CKE, GitHub, PRs, quantization")
            for text in ("second engine", "get hub bearings", "cke serve --cke", "/tmp/cke",
                         "https://github.com/cke/prs", "`git hub`", "cke.py", "my-cke"):
                self.assertEqual(normalize(text), text)

    def test_hint_requires_evidence_and_consistent_surrounding_words(self):
        hint = "P3, Ryzen"
        first = "please check B3 and horizon for free space"
        self.assertFalse(voice_agent.ambiguous_hosts(first, ""))
        self.assertFalse(voice_agent.ambiguous_hosts("look at the horizon", hint))
        self.assertFalse(voice_agent.ambiguous_hosts("cell B3", hint))
        improved = voice_agent.improved_hypothesis
        self.assertTrue(improved(first, "please check P3 and Ryzen for free space", 5, hint))
        self.assertFalse(improved(first, "P3 Ryzen run a different command", 5, hint))
        self.assertFalse(improved("the", "P3 " * 22, 24, hint))
        self.assertFalse(improved("the", "too short", 24, hint))

    def test_optional_decoder_context(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, XDG_CONFIG_HOME=root):
            folder = Path(root)/"linuxutilities"
            folder.mkdir()
            hint = folder/"voice-hint.txt"
            self.assertEqual(voice_agent.recognition_hint(), "")
            hint.write_text("P3, Ryzen, CKE.\n")
            self.assertEqual(voice_agent.recognition_hint(), "P3, Ryzen, CKE.")
            for invalid in ("a"*150, "<|startoftranscript|>", "bad\nline"):
                hint.write_text(invalid)
                self.assertEqual(voice_agent.recognition_hint(), "")

    def test_optional_local_vocabulary(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, XDG_CONFIG_HOME=root):
            folder = Path(root)/"linuxutilities"
            folder.mkdir()
            vocab = folder/"voice-vocabulary.json"
            vocab.write_text(json.dumps({"seek unl": "short", "seek unl engine": "C-Kernel-Engine",
                                         "unsafe": "$(id)", "invalid": 4}))
            self.assertEqual(voice_agent.technical_dictation("Seek Unl Engine unsafe invalid"),
                             "C-Kernel-Engine unsafe invalid")
            vocab.write_text("{")
            self.assertEqual(voice_agent.technical_dictation("seek unl engine"), "seek unl engine")

    def test_microphone_label_resolves_named_and_numeric_sources(self):
        name = "alsa_input.example.source"
        sources = f"Source #11\n\tName: {name}\n\tDescription: Digital Microphone\n"
        with patch.object(voice_agent.subprocess, "run", return_value=Mock(stdout=sources)) as run:
            self.assertEqual(voice_agent.microphone_label(name), f"Digital Microphone [{name}]")
            self.assertEqual(run.call_args.args[0], ["pactl", "list", "sources"])
        inspect = 'id 62, type PipeWire:Interface:Node\n  * node.description = "Sony Headset Microphone"\n'
        with patch.object(voice_agent.subprocess, "run", return_value=Mock(stdout=inspect)) as run:
            self.assertEqual(voice_agent.microphone_label("62"), "Sony Headset Microphone [62]")
            self.assertEqual(run.call_args.args[0], ["wpctl", "inspect", "62"])

    def test_microphone_label_default_and_lookup_failure_are_explicit(self):
        name = "alsa_input.example.source"
        sources = f"Source #11\n\tName: {name}\n\tDescription: Internal Microphone\n"
        with patch.object(voice_agent.subprocess, "run",
                          side_effect=[Mock(stdout=name + "\n"), Mock(stdout=sources)]):
            self.assertEqual(voice_agent.microphone_label(None),
                             f"system default: Internal Microphone [{name}]")
        with patch.object(voice_agent.subprocess, "run", side_effect=OSError("pactl missing")):
            self.assertEqual(voice_agent.microphone_label(name), name)

    def test_open_ended_keyboard_capture_passes_three_minutes_and_waits_for_enter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recording.wav"
            proc = Mock(pid=123)
            proc.poll.return_value = None
            proc.communicate.return_value = (None, "")

            def start_recorder(*args, **kwargs):
                with wave.open(str(path), "wb") as recording:
                    recording.setparams((1, 2, 16000, 0, "NONE", ""))
                    recording.writeframes(bytes(32))
                return proc

            with patch.object(voice_agent.subprocess, "Popen", side_effect=start_recorder), \
                 patch.object(voice_agent.time, "monotonic", side_effect=[0, 179, 181, 1200]), \
                 patch.object(voice_agent.select, "select", side_effect=[
                     ([], [], []), ([], [], []), ([sys.stdin], [], [])
                 ]) as poll_input, \
                 patch("builtins.input", return_value="") as enter, \
                 patch.object(voice_agent.os, "killpg") as stop:
                voice_agent._capture_audio(path, None, max_seconds=None,
                                           gamepad_fd=None, ptt_button=None, gamepad_toggle=False)
            self.assertEqual(poll_input.call_count, 3)
            enter.assert_called_once()
            stop.assert_called_once_with(proc.pid, voice_agent.signal.SIGINT)

    def test_recording_meter_uses_recent_wav_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recording.wav"
            self.assertIsNone(voice_agent.recording_level(path))
            with wave.open(str(path), "wb") as recording:
                recording.setnchannels(1)
                recording.setsampwidth(2)
                recording.setframerate(16000)
                recording.writeframes(struct.pack("<1600h", *([0] * 1600)))
            silent = voice_agent.recording_level(path)
            self.assertEqual(silent, (0.0, False))
            self.assertIn("silence", voice_agent.microphone_meter(silent, 2))
            self.assertIn("open-ended", voice_agent.microphone_meter(silent, 181))
            self.assertIn("1:05 remaining", voice_agent.microphone_meter(silent, 15, 65))
            with wave.open(str(path), "wb") as recording:
                recording.setnchannels(1)
                recording.setsampwidth(2)
                recording.setframerate(16000)
                recording.writeframes(struct.pack("<1600h", *([5000] * 1600)))
            self.assertIn("sound", voice_agent.microphone_meter(voice_agent.recording_level(path), 3))
            with wave.open(str(path), "wb") as recording:
                recording.setnchannels(1)
                recording.setsampwidth(2)
                recording.setframerate(16000)
                recording.writeframes(struct.pack("<1600h", *([32767] * 1600)))
            self.assertIn("CLIPPING", voice_agent.microphone_meter(voice_agent.recording_level(path), 4))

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

    def test_git_dictation_preserves_literal_pairs_and_possessives(self):
        cases = {
            "Review the pairs on GitHub.": "Review the PRs on GitHub.",
            "Merge both pears into main.": "Merge both PRs into main.",
            "Those pairs have merge conflicts.": "Those PRs have merge conflicts.",
            "Close the PR’s on git hub.": "Close the PRs on GitHub.",
            "Review P R S.": "Review PRs.",
            "This PR’s title is wrong.": "This PR’s title is wrong.",
            "Review the pairs of coordinates on GitHub.": "Review the pairs of coordinates on GitHub.",
            "The code merges key-value pairs.": "The code merges key-value pairs.",
            "List the pairs.": "List the pairs.",
            "Keep `review the pairs on GitHub` verbatim.": "Keep `review the pairs on GitHub` verbatim.",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(voice_agent.technical_dictation(raw), expected)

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
            audio = base / "dictation.wav"
            for samples, expect_seek in ((16000 * 30, False), (16000 * 30 + 1, True)):
                with self.subTest(samples=samples):
                    with wave.open(str(audio), "wb") as wav:
                        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        wav.writeframes(bytes(samples * 2))
                    with patch.object(voice_agent, "run_checked", side_effect=fake_run) as run:
                        self.assertEqual(voice_agent.transcribe(audio, report, base,
                                                                voice_agent.DEFAULT_MODEL, base / "run"), "hello")
                    self.assertEqual("--timestamps" in run.call_args.args[0], expect_seek)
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
