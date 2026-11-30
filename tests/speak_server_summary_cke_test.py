import importlib.util
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/speak_server_summary_cke.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("speak_server_summary_cke", SCRIPT)
speaker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(speaker)


class SpeakServerSummaryTest(unittest.TestCase):
    def test_normalization_preserves_technical_terms_and_numbers(self):
        self.assertEqual(speaker.spoken_words("CKE #862 Qwen"),
                         ["c", "k", "e", "hash", "eight", "six", "two", "qwen"])
        self.assertEqual(speaker.spoken_words("-3.5 +2"),
                         ["minus", "three", "point", "five", "plus", "two"])
        self.assertEqual(speaker.spoken_words("A-3 file.txt"),
                         ["a", "hyphen", "three", "file", "period", "txt"])
        self.assertEqual(speaker.spoken_words("one — two → three"),
                         ["one", "em", "dash", "two", "right", "arrow", "three"])
        self.assertEqual(speaker.spoken_words("“yes” … •"),
                         ["left", "quote", "yes", "right", "quote", "ellipsis", "bullet"])
        with self.assertRaisesRegex(ValueError, "cannot preserve character"):
            speaker.spoken_words("one ☃ two")

    def test_chunks_are_bounded_and_missing_words_fail(self):
        lexicon = {"one": 3, "two": 3, "three": 3}
        chunks = speaker.make_chunks(["one", "two", "three"], lexicon, limit=10)
        self.assertEqual(chunks, ["one two.", "three."])
        with self.assertRaisesRegex(ValueError, "missing"):
            speaker.make_chunks(["missing"], lexicon)

    def test_summary_chunk_budget_rejects_empty_and_overlong_audio(self):
        with self.assertRaisesRegex(ValueError, "no speakable words"):
            speaker.require_bounded_chunks([])
        with self.assertRaisesRegex(ValueError, "shorten the agent summary"):
            speaker.require_bounded_chunks(["one.", "two.", "three."], maximum=2)
        speaker.require_bounded_chunks(["one.", "two."], maximum=2)

    def test_synthesis_failure_cleans_remote_files_and_keeps_prior_output(self):
        commands = []

        def fake_ssh(command, **_kwargs):
            commands.append(command)
            if "native-kokoro-text" in command:
                raise subprocess.CalledProcessError(1, command)

        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "summary.wav"
            output.write_bytes(b"previous audio")
            with patch.object(speaker, "ssh", side_effect=fake_ssh), \
                    patch.object(speaker.uuid, "uuid4") as uuid4:
                uuid4.return_value.hex = "a" * 32
                with self.assertRaises(subprocess.CalledProcessError):
                    speaker.synthesize(["one."], output, play=False)
            self.assertEqual(output.read_bytes(), b"previous audio")
            self.assertFalse(list(Path(temp).glob("*.partial")))
        self.assertTrue(any(command.startswith("rm -f -- ") for command in commands))
        self.assertTrue(any(command.startswith("rmdir -- ") for command in commands))

    def test_successful_synthesis_replaces_output_atomically(self):
        commands = []

        def fake_ssh(command, **_kwargs):
            commands.append(command)

        def fake_run(argv, **_kwargs):
            self.assertEqual(argv[0], "scp")
            with wave.open(argv[-1], "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(24000)
                wav.writeframes(b"\x01\x00" * 4)

        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "summary.wav"
            with patch.object(speaker, "ssh", side_effect=fake_ssh), \
                    patch.object(speaker.subprocess, "run", side_effect=fake_run):
                speaker.synthesize(["one.", "two."], output, play=False)
            with wave.open(str(output), "rb") as wav:
                self.assertEqual(wav.getnframes(), 8)
            self.assertEqual(os.stat(output).st_mode & 0o777, 0o600)
            self.assertFalse(list(Path(temp).glob("*.partial")))
        self.assertTrue(any(command.startswith("rm -f -- ") for command in commands))
        self.assertTrue(any(command.startswith("rmdir -- ") for command in commands))


if __name__ == "__main__":
    unittest.main()
