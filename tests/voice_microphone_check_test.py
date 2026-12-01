import array
import importlib.util
from pathlib import Path
import tempfile
import unittest
import wave


SPEC = importlib.util.spec_from_file_location(
    "voice_microphone_check",
    Path(__file__).resolve().parents[1] / "scripts" / "voice_microphone_check.py",
)
microphone = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(microphone)


class MicrophoneCheckTest(unittest.TestCase):
    def test_reports_recorded_duration_and_level(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "check.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(array.array("h", [100, -100] * 8000).tobytes())
            duration, rms = microphone.inspect_wav(path)
            self.assertEqual(duration, 1.0)
            self.assertEqual(rms, 100.0)


if __name__ == "__main__":
    unittest.main()
