#!/usr/bin/env python3
"""Focused tests for the standalone record/transcribe/send command."""

from pathlib import Path
import json
import tempfile
import wave
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_note
import voice_agent


class VoiceNoteTest(unittest.TestCase):
    def test_narration_mode_preserves_raw_words_and_never_sends_to_pane(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def record(audio, mic, **options):
                self.assertIsNone(options["max_seconds"])
                with wave.open(str(audio), "wb") as wav:
                    wav.setparams((1, 2, 16000, 0, "NONE", ""))
                    wav.writeframes(bytes(32000))
            def decode(audio, report, *args, **kwargs):
                report.write_text(json.dumps({
                    "status": "ok", "decoder": {"transcript_text": "Review the pairs on GitHub."},
                    "segments": [{"source_frame_start": 0, "source_frame_consumed_end": 16000,
                                  "decoder": {"stop": "eos"}}]}))
                return "Review the PRs on GitHub."
            with patch.object(sys, "argv", ["voice_note", "--out-dir", tmp, "--pane-id", "test", "--read-reply"]), \
                 patch.object(sys.stdin, "isatty",return_value=True), patch("builtins.input",return_value="n"), \
                 patch.object(voice_note,"record_audio",side_effect=record), \
                 patch.object(voice_note,"transcribe",side_effect=decode), patch.object(voice_note,"send_to_shell") as send:
                self.assertEqual(voice_note.main(), 0)
                send.assert_not_called()
            directory = next(root.iterdir())
            self.assertIn("PRs", (directory/"transcript.txt").read_text())
            self.assertIn("pairs", (directory/"transcript.raw.txt").read_text())
            report = directory/"whisper.json"
            data = json.loads(report.read_text())
            data["segments"][0]["source_frame_consumed_end"] = 15999
            report.write_text(json.dumps(data))
            with self.assertRaisesRegex(voice_note.VoiceError,"15999 of 16000"):
                voice_note.narration_coverage(directory/"recording.wav", report)

    def test_detects_sony_source_only_in_sources_section(self):
        status = """Audio\n ├─ Devices:\n │  99. WH-1000XM6 [bluez5]\n ├─ Sources:\n │  63. Internal microphone\n │  * 64. WH-1000XM6 Headset Microphone\n ├─ Source endpoints:\nVideo\n ├─ Sources:\n │  65. Sony camera\n"""
        with patch.object(voice_note.subprocess, "run", return_value=Mock(stdout=status)):
            self.assertEqual(voice_note.sony_source(), "64")

    def test_switches_connected_sony_to_mic_profile(self):
        music = """Audio\n ├─ Devices:\n │  78. WH-1000XM6 [bluez5]\n ├─ Sources:\n │  62. Internal microphone\n ├─ Source endpoints:\n"""
        call = """Audio\n ├─ Devices:\n │  78. WH-1000XM6 [bluez5]\n ├─ Sources:\n │  91. WH-1000XM6 Headset Microphone\n ├─ Source endpoints:\n"""
        with patch.object(voice_agent.subprocess, "run", side_effect=[Mock(stdout=music), Mock(returncode=0), Mock(stdout=call)]) as run:
            self.assertEqual(voice_agent.prepare_sony_microphone(), "91")
            self.assertEqual(run.call_args_list[1].args[0][-1], "mic-mode")

    def test_does_not_switch_when_sony_microphone_is_already_exposed(self):
        call = """Audio\n ├─ Devices:\n │  78. WH-1000XM6 [bluez5]\n ├─ Sources:\n │  91. WH-1000XM6 Headset Microphone\n ├─ Source endpoints:\n"""
        with patch.object(voice_agent.subprocess, "run", return_value=Mock(stdout=call)) as run:
            self.assertEqual(voice_agent.prepare_sony_microphone(), "91")
            run.assert_called_once()

    def test_recording_releases_sony_profile_hold_on_failure(self):
        with patch.object(voice_agent, "sony_audio_status", return_value=(True, None)), \
             patch.object(voice_agent, "prepare_sony_microphone", return_value="91"), \
             patch.object(voice_agent, "_capture_audio", side_effect=voice_agent.VoiceError("capture failed")), \
             patch.object(voice_agent.subprocess, "run") as run:
            with self.assertRaisesRegex(voice_agent.VoiceError, "capture failed"):
                voice_agent.record_audio(Path("/tmp/unused-sony-test.wav"), None)
            self.assertEqual(run.call_args_list[0].args[0][-2], "mic-hold")
            self.assertEqual(run.call_args_list[-1].args[0][-1], "mic-release")

    def test_send_requires_explicit_confirmation(self):
        with patch("builtins.input", return_value="no"), patch.object(voice_note.subprocess, "run") as run:
            voice_note.send_to_window("hello\nworld", "0x00a5ac3e", True)
            run.assert_not_called()

    def test_confirmed_send_uses_existing_script_and_flattens_lines(self):
        with patch("builtins.input", return_value="SEND"), patch.object(voice_note.subprocess, "run") as run:
            voice_note.send_to_window("hello\nworld", "0x00a5ac3e", True)
            self.assertEqual(run.call_args.args[0][-3:], ["--text", "hello world", "--submit"])

    def test_enter_submits_window_and_send_types_window_draft(self):
        with patch("builtins.input", return_value=""), patch.object(voice_note.subprocess, "run") as run:
            voice_note.send_to_window("hello", "0x00a5ac3e", False)
            self.assertEqual(run.call_args.args[0][-1], "--submit")
        with patch("builtins.input", return_value="SEND"), patch.object(voice_note.subprocess, "run") as run:
            voice_note.send_to_window("hello", "0x00a5ac3e", False)
            self.assertNotIn("--submit", run.call_args.args[0])

    def test_rejects_invalid_window_id(self):
        with self.assertRaises(ValueError):
            voice_note.send_to_window("hello", "0x123; echo bad", False)

    def test_pane_send_requires_explicit_confirmation(self):
        target = ("window-uuid", "pane-uuid", "Window 3", "Shell 2: CKE")
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch("builtins.input", return_value="no"), \
             patch.object(voice_note, "send_to_pane") as send:
            voice_note.send_to_shell("hello", 3, 2, True)
            send.assert_not_called()

    def test_confirmed_pane_send_uses_exact_target(self):
        target = ("window-uuid", "pane-uuid", "Window 3", "Shell 2: CKE")
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch("builtins.input", return_value="SEND"), \
             patch.object(voice_note, "send_to_pane", return_value="Enter sent") as send:
            voice_note.send_to_shell("hello CKE\n", 3, 2, True)
            send.assert_called_once_with(target, "hello CKE", submit=True)

    def test_enter_submits_pane_and_send_types_pane_draft(self):
        target = ("window-uuid", "pane-uuid", "Window 3", "Shell 2: CKE")
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch("builtins.input", return_value=""), \
             patch.object(voice_note, "send_to_pane", return_value="Enter sent") as send:
            voice_note.send_to_shell("hello", 3, 2, False)
            send.assert_called_once_with(target, "hello", submit=True)
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch("builtins.input", return_value="SEND"), \
             patch.object(voice_note, "send_to_pane", return_value="draft typed") as send:
            voice_note.send_to_shell("hello", 3, 2, False)
            send.assert_called_once_with(target, "hello", submit=False)

    def test_tts_off_plain_and_long_agent_requests_skip_readback(self):
        target = ("win", "pane", "Window 1", "Shell 2")
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(voice_note, "resolve_pane_id", return_value=target),
            patch.object(voice_note, "local_agent_workspace", return_value=Path(tmp)),
            patch.object(voice_note, "new_request") as request,
            patch.object(voice_note, "send_to_pane") as send,
            patch.object(voice_note.subprocess, "run") as play,
            patch("builtins.input", return_value=""),
        ):
            voice_note.send_to_shell("plain", None, None, True, pane_id="pane", ask_tts=True)
            self.assertEqual(send.call_args.args[1], "plain")
            self.assertTrue(send.call_args.kwargs["submit"])
            send.call_args.kwargs["verify_agent"]()
            source = Path(tmp) / "transcript.txt"
            for words in ("hello", "long " * voice_note.MAX_BYTES):
                source.write_text(words)
                voice_note.send_to_shell(words, None, None, True, pane_id="pane",
                                         review=lambda *_: True, verify_agent=Mock(), transcript_path=source)
                prompt = send.call_args.args[1]
                self.assertIn("hello" if words == "hello" else str(source), prompt)
                self.assertNotIn("Accessibility response", prompt)
            request.assert_not_called()
            play.assert_not_called()

    def test_long_local_dictation_uses_saved_file_and_preserves_readback(self):
        target = ("window", "pane", "Window 1", "Shell 2: Copilot")
        record = {"id": "voice-test", "summary_path": "/tmp/voice-test.txt"}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "transcript.txt"
            words = "café " * 900
            source.write_text(words + "\n", encoding="utf-8")
            with patch.object(voice_note, "resolve_target", return_value=target), \
                 patch.object(voice_note, "local_agent_workspace", return_value=Path(tmp)), \
                 patch.object(voice_note, "new_request", return_value=record), \
                 patch.object(voice_note, "register_request") as register, \
                 patch.object(voice_note, "update_request"), \
                 patch.object(voice_note, "send_to_pane", return_value="draft typed") as send, \
                 patch("builtins.input", side_effect=["CANCEL", "SEND"]):
                voice_note.send_to_shell(words, 1, 2, False, read_reply=True, transcript_path=source)
                register.assert_not_called()
                send.assert_not_called()
                voice_note.send_to_shell(words, 1, 2, False, read_reply=True, transcript_path=source)
                register.assert_called_once()
                prompt = send.call_args.args[1]
                self.assertIn(str(source), prompt)
                self.assertIn("Request ID: voice-test", prompt)
                self.assertLessEqual(len(prompt.encode()), voice_note.MAX_BYTES)
                self.assertFalse(send.call_args.kwargs["submit"])
                self.assertEqual(source.read_text(encoding="utf-8"), words + "\n")

    def test_long_ssh_dictation_only_copies_after_explicit_choice(self):
        target = ("window", "pane", "Window 1", "Shell 2: SSH")
        text = "x" * 4271
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch.object(voice_note, "foreground_ssh_panes", return_value={"pane":"1:20"}), \
             patch.object(voice_note, "send_to_pane") as send, \
             patch.object(voice_note.subprocess, "run") as run, \
             patch("builtins.input", side_effect=["", "COPY"]):
            voice_note.send_to_shell(text, 1, 2, False, ssh_session="1:20")
            run.assert_not_called()
            voice_note.send_to_shell(text, 1, 2, False, ssh_session="1:20")
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs["input"], text)
            send.assert_not_called()

    def test_pane_send_rejects_embedded_newline(self):
        with patch.object(voice_note, "resolve_target") as resolve:
            with self.assertRaises(voice_note.DeliveryError):
                voice_note.send_to_shell("hello\nCKE", 3, 2, False)
            resolve.assert_not_called()

    def test_readback_follows_only_an_explicit_submission(self):
        target = ("window", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073", "Window 1", "Shell 5")
        record = {"id": "voice-test", "summary_path": "/tmp/voice-test.txt"}
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch.object(voice_note, "local_agent_workspace", return_value=Path("/work")), \
             patch.object(voice_note, "new_request", return_value=record), \
             patch.object(voice_note, "register_request"), patch.object(voice_note, "update_request"), \
             patch.object(voice_note, "send_to_pane", return_value="sent"), \
             patch.object(voice_note, "confirm_delivery", side_effect=[False, True]), \
             patch.object(voice_note.subprocess, "run") as player:
            voice_note.send_to_shell("hello", 1, 5, False, read_reply=True)
            player.assert_not_called()
            voice_note.send_to_shell("hello", 1, 5, False, read_reply=True)
            self.assertEqual(player.call_args.args[0][2:], ["--id", "voice-test", "--wait", "3600", "--play"])

    def test_summary_return_is_appended_only_after_confirmation(self):
        target = ("window-uuid", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073",
                  "Window 1", "Shell 5: Antsand")
        record = {"id": "voice-test", "summary_path": "/tmp/voice-test.txt"}
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch.object(voice_note, "local_agent_workspace", return_value=Path("/work/antsand")), \
             patch.object(voice_note, "new_request", return_value=record), \
             patch.object(voice_note, "register_request") as register, \
             patch.object(voice_note, "update_request") as update, \
             patch.object(voice_note, "send_to_pane", return_value="draft typed") as send, \
             patch("builtins.input", return_value="no"):
            voice_note.send_to_shell("hello", 1, 5, False, True)
            register.assert_not_called()
            send.assert_not_called()
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch.object(voice_note, "local_agent_workspace", return_value=Path("/work/antsand")), \
             patch.object(voice_note, "new_request", return_value=record), \
             patch.object(voice_note, "register_request") as register, \
             patch.object(voice_note, "update_request") as update, \
             patch.object(voice_note, "send_to_pane", return_value="draft typed") as send, \
             patch("builtins.input", return_value="SEND"):
            voice_note.send_to_shell("hello", 1, 5, False, True)
            register.assert_called_once_with(record)
            self.assertIn("Request ID: voice-test", send.call_args.args[1])
            self.assertIn("/tmp/voice-test.txt", send.call_args.args[1])
            update.assert_called_once_with("voice-test", delivery="draft_typed")

    def test_ssh_review_and_session_replacement(self):
        target = ("window", "pane", "Window 1", "Shell 2")
        for answer, expected in [("", False), ("SEND", True), ("DRAFT", False), ("CANCEL", None)]:
            with patch.object(voice_note, "resolve_pane_id", return_value=target), \
                 patch.object(voice_note, "foreground_ssh_panes", return_value={"pane": "2:61"}) as sessions, \
                 patch("builtins.input", return_value=answer), patch.object(voice_note, "send_to_pane") as send:
                voice_note.send_to_shell("hello", None, None, False, pane_id="pane", ssh_session="2:61")
                if expected is None:
                    send.assert_not_called()
                else:
                    self.assertEqual(send.call_args.args, (target, "hello"))
                    self.assertIs(send.call_args.kwargs["submit"], expected)
                    check = send.call_args.kwargs["verify_agent"]
                    check()
                    sessions.return_value = {"pane": "2:70"}
                    with self.assertRaisesRegex(voice_note.DeliveryError, "SSH session changed"):
                        check()

    def test_summary_return_rejects_unverified_local_agent(self):
        target = ("window-uuid", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073",
                  "Window 1", "Shell 5: Antsand")
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch.object(voice_note, "local_agent_workspace", return_value=None):
            with self.assertRaisesRegex(voice_note.DeliveryError, "verified local agent workspace"):
                voice_note.send_to_shell("hello", 1, 5, False, True)

    def test_enter_submits_summary_request_and_marks_enter_sent(self):
        target = ("window-uuid", "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073",
                  "Window 1", "Shell 5: Antsand")
        record = {"id": "voice-test", "summary_path": "/tmp/voice-test.txt"}
        with patch.object(voice_note, "resolve_target", return_value=target), \
             patch.object(voice_note, "local_agent_workspace", return_value=Path("/work/antsand")), \
             patch.object(voice_note, "new_request", return_value=record), \
             patch.object(voice_note, "register_request"), \
             patch.object(voice_note, "update_request") as update, \
             patch.object(voice_note, "send_to_pane", return_value="Enter sent") as send, \
             patch("builtins.input", return_value=""):
            voice_note.send_to_shell("hello", 1, 5, False, True)
            self.assertTrue(send.call_args.kwargs["submit"])
            update.assert_called_once_with("voice-test", delivery="enter_sent")

    def test_pane_id_routes_to_same_uuid_and_marks_instruction_boundary(self):
        pane_id = "urn:uuid:a95d276d-30c8-4438-9658-d4f138d07073"
        target = ("window-uuid", pane_id, "Window 2", "Shell 1: Antsand")
        record = {"id": "voice-test", "summary_path": "/tmp/voice-test.txt"}
        with patch.object(voice_note, "resolve_pane_id", return_value=target) as resolve, \
             patch.object(voice_note, "resolve_target") as numbered, \
             patch.object(voice_note, "local_agent_workspace", return_value=Path("/work/antsand")), \
             patch.object(voice_note, "new_request", return_value=record), \
             patch.object(voice_note, "register_request"), \
             patch.object(voice_note, "update_request"), \
             patch.object(voice_note, "send_to_pane", return_value="Enter sent") as send, \
             patch("builtins.input", return_value=""):
            voice_note.send_to_shell("Please summarize", None, None, False, True, pane_id)
            resolve.assert_called_once_with(pane_id)
            numbered.assert_not_called()
            message = send.call_args.args[1]
            self.assertIn("[User request] Please summarize [End user request]", message)
            self.assertIn("[Accessibility response instruction]", message)
            self.assertNotIn("\n", message)


if __name__ == "__main__":
    unittest.main()
