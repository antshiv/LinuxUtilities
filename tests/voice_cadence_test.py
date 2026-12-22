from pathlib import Path
import sys
import tempfile
from unittest import TestCase
import wave
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_cadence as vc


class CadenceTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "raw.wav"
        self.dest = Path(folder.name) / "adjusted.wav"

    def render(self, words, pad=300, level=800):
        silence = np.zeros(pad * 24, dtype="<i2")
        syllable = np.full(2400, level, dtype="<i2")
        # Preserve an internal 200 ms silence and both sides of every syllable.
        block = np.concatenate(
            [silence, syllable, np.zeros(4800, dtype="<i2"), -syllable, silence]
        )
        samples = np.tile(block, len(words))
        with wave.open(str(self.source), "wb") as out:
            out.setparams((1, 2, 24000, 0, "NONE", ""))
            out.writeframes(samples.tobytes())
        raw = self.source.read_bytes()
        cues = [(i * len(block) / 24000, word) for i, word in enumerate(words)]
        file, adjusted = vc.smooth(self.source, cues, self.dest)
        self.assertEqual(self.source.read_bytes(), raw)
        with wave.open(str(file)) as audio:
            data = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
        return data, adjusted, samples

    def test_words_clauses_sentences_and_timestamps(self):
        words = ["the", "cat,", "jumped.", "Done"]
        data, cues, raw = self.render(words)
        self.assertEqual([text for t, text in cues], words)
        self.assertEqual([round(t * 1000) for t, text in cues], [0, 725, 1255, 2015])
        self.assertEqual(len(data), 24 * (600 + 4 * 400 + 50 + 210 + 510))
        np.testing.assert_array_equal(data[data != 0], raw[raw != 0])
        self.assertEqual(vc.gap_ms("Dr."), 50)
        self.assertEqual(vc.gap_ms("Really?”"), 510)

    def test_short_gaps_and_quiet_clips_untouched(self):
        for pad, level in [(10, 800), (300, 0), (300, 8), (300, 100)]:
            data, _, raw = self.render(["a", "b"], pad, level)
            if level == 100:
                np.testing.assert_array_equal(data[data != 0], raw[raw != 0])
            else:
                np.testing.assert_array_equal(data, raw)

    @patch.dict("os.environ", ANTSHIV_RAW_PAUSES="1")
    def test_raw_override(self):
        data, _, raw = self.render(["a", "b"])
        np.testing.assert_array_equal(data, raw)

    def test_missing_sentence_pause_and_abbreviation(self):
        data, cues, raw = self.render(["Dr.", "Chen.", "Next"], pad=10)
        np.testing.assert_array_equal(data[data != 0], raw[raw != 0])
        self.assertEqual([round(t*1000) for t, _ in cues], [0, 420, 1330])
        self.assertEqual(vc.gap_ms("does"), 50)
        self.assertEqual(vc.gap_ms("3.14"), 50)
        self.assertEqual(vc.gap_ms("then:"), 310)
        self.assertEqual(vc.gap_ms("wait…"), 600)
