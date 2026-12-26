import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import asr_benchmark as bench


class BenchmarkTests(unittest.TestCase):
    def test_public_audio_is_frozen_and_scored(self):
        cases = json.loads(bench.PUBLIC.read_text())
        self.assertGreaterEqual(len(cases), 3)
        for case in cases:
            wav = bench.PUBLIC.parent/case["audio"]
            self.assertEqual(wav.parent.resolve(), bench.PUBLIC.parent)
            self.assertEqual(hashlib.sha256(wav.read_bytes()).hexdigest(), case["sha256"])
            self.assertFalse(bench.score(case, case["baseline"])["failures"])

    def test_insertions_deletions_substitutions_and_improvements(self):
        case = dict(reference="Please open my notes", baseline="please open notes")
        self.assertEqual(bench.score(case, "Please, OPEN my notes!")["wer"], 0)
        self.assertEqual(bench.score(case, "please view notes now")["errors"], 3)
        self.assertIn("wer-regression", bench.score(case, "please view")["failures"])
        self.assertFalse(bench.score(case, "please view my notes")["failures"])

    def test_private_anchors_are_not_mistaken_for_ground_truth(self):
        case = dict(baseline="the", min_words=4, required=["P3", "Whisper Base"])
        result = bench.score(case, "On P3 run Whisper Base")
        self.assertNotIn("wer", result)
        self.assertEqual(result["baseline_missing_terms"], 2)
        self.assertFalse(result["failures"])
        self.assertIn("missing-terms", bench.score(case, "on p30 run Whisper Base")["failures"])
        self.assertIn("missing-speech", bench.score(case, "the")["failures"])
        self.assertIn("empty-or-loop", bench.score(case, "P3 Whisper Base " * 15)["failures"])
        self.assertNotIn("Whisper", json.dumps(result))
        with self.assertRaises(ValueError):
            bench.score(dict(baseline="wrong"), "wrong")
