#!/usr/bin/env python3
"""Focused tests for the standalone record/transcribe/send command."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_note
import voice_agent


class VoiceNoteTest(unittest.TestCase):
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

    def test_rejects_invalid_window_id(self):
        with self.assertRaises(ValueError):
            voice_note.send_to_window("hello", "0x123; echo bad", False)


if __name__ == "__main__":
    unittest.main()
