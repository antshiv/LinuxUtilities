"""Checks for local training data. Never access the user's real library."""

import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ai_lab_data as data
import voice_agent


class LabTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        for mock in (
            patch.dict(os.environ, XDG_CONFIG_HOME=folder.name),
            patch.object(
                data, "VOCAB", self.base / "linuxutilities/voice-vocabulary.json"
            ),
            patch.object(data, "ROOT", self.base / "library"),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def test_explicit_vocabulary(self):
        data.change_term("B3", "P3")
        self.assertEqual(voice_agent.technical_dictation("b3 B32 `B3`"), "P3 B32 `B3`")
        with self.assertRaises(ValueError):
            data.change_term("b3", "P4")
        with self.assertRaises(ValueError):
            data.change_term("a", "b; exit")
        data.change_term("b3")
        self.assertEqual(data.vocabulary(), {})

    def test_review_and_export(self):
        for kind, ext in (("dictation", ".wav"), ("voice", ".wav"), ("ocr", ".png")):
            source = self.base / (kind + ext)
            source.write_bytes(b"original")
            key = data.approve(kind, source, "B3", "P3")
            with self.assertRaises(ValueError):
                data.approve(kind, source, "B3", "P4")
            self.assertEqual(data.vocabulary(), {})
            source.write_bytes(b"changed")
            target = self.base / (kind + ".zip")
            data.export(kind, target)
            self.assertEqual(target.stat().st_mode & 0o077, 0)
            with zipfile.ZipFile(target) as z:
                row = json.loads(z.read("examples.jsonl"))
                self.assertEqual(row["text"], "P3")
                self.assertEqual(z.read(row["media"]), b"original")
            with self.assertRaises(FileExistsError):
                data.export(kind, target)
            data.remove(kind, key)
            self.assertFalse((data.ROOT / row["media"]).exists())
            self.assertEqual(source.read_bytes(), b"changed")
            self.assertFalse(data.examples(kind))

    def test_speech_approval_and_repeat_suggestions(self):
        import wave
        with patch.dict(os.environ, HOME=str(self.base)):
            for i, replacement in enumerate(["Ryzen", "Ryzen", "Rising"]):
                folder = self.base/"VoiceNotes"/f"studio-{i}"
                folder.mkdir(parents=True)
                note = folder/"transcript.txt"
                note.write_text("Check Ryzen.")
                (folder/"transcript.raw.txt").write_text("Check horizon.")
                audio = folder/"recording.wav"
                with wave.open(str(audio), "wb") as out:
                    out.setparams((1, 2, 16000, 0, "NONE", ""))
                    out.writeframes(bytes([i+1, 0])*16000)
                review = data.speech_review(note)
                self.assertEqual(review[0], "Check horizon.")
                data.approve_speech(note, f"Check {replacement}.", review)
                self.assertEqual(data.repeated_corrections(),
                                 [(2, "horizon", "Ryzen")] if i == 1 else [])
                self.assertFalse(data.vocabulary())
                with self.assertRaises(ValueError):
                    data.approve_speech(note, "Duplicate", review)
            self.assertIn(note, data.recordings())
            note.with_name("system.wav").touch()
            self.assertNotIn(note, data.recordings())
            with self.assertRaises(ValueError):
                data.speech_review(note)
            note.with_name("system.wav").unlink()
            audio.write_bytes(audio.read_bytes() + b"x")
            with self.assertRaises(ValueError):
                data.approve_speech(note, "Changed", review)
            audio.unlink()
            audio.symlink_to(note)
            self.assertFalse(data.speech_source(note))
            self.assertFalse(data.corrections("same", "same extra"))
            self.assertFalse(data.corrections("1234", "4567"))

    def test_intent_validation(self):
        for label, text in (
            ("window", "Window NUMBER seven!"),
            ("unsafe", "open"),
            ("shell", " "),
        ):
            with self.assertRaises(ValueError):
                data.approve("intent", None, label, text)
        data.approve("intent", None, "window", "Show my purple window")
        with self.assertRaises(ValueError):
            data.approve("intent", None, "shell", "show my purple window!")

    def test_transcript_edits(self):
        before = "Open Sea Kernel Engine on B3."
        after = "Open C-Kernel-Engine on P3."
        self.assertEqual(
            [
                (before[slice(*a)], after[slice(*b)])
                for a, b in data.changed_spans(before, after)
            ],
            [("Sea Kernel Engine", "C-Kernel-Engine"), ("B3", "P3")],
        )
        self.assertEqual(data.changed_spans("café", "café!"), [(None, (4, 5))])
        self.assertEqual(data.changed_spans("a b", "a"), [((2, 3), None)])
        self.assertFalse(data.changed_spans("x y", "x   y"))

    def test_resources(self):
        prev, _ = data.resources()
        _, (cpu, ram, free) = data.resources(prev)
        self.assertTrue(cpu is None or 0 <= cpu <= 100)
        self.assertTrue(0 <= ram <= 100)
        self.assertGreaterEqual(free, 0)
