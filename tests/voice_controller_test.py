import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_controller as vc


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(vc, "navigation_cue"))

    @patch.object(vc, "say")
    @patch.object(vc, "press", side_effect=[1, 1, 3, 4])
    def test_three_distinct_buttons(self, press, say):
        self.assertEqual(vc.controls(None), [1, 3, 4])

    @patch.object(vc, "say")
    def test_review_requires_deliberate_talk(self, say):
        row = ("window", "pane", "Window 2", "Shell 3")
        for button, expected in ((2, True), (3, None), (None, None)):
            with patch.object(vc, "press", return_value=button):
                self.assertIs(vc.review_turn(None, 2, 3, row, "hello"), expected)
        self.assertIn("Window 2", say.call_args_list[0].args[0])

    def test_next_window_then_confirmed_route(self):
        rows = [(("one", "pane1", "Window 1", "Shell 1"), "Codex"),
                (("two", "pane2", "Window 2", "Shell 3"), "Qwen")]
        device = Mock()
        device.open.return_value = open("/dev/null", "rb")
        with patch.object(vc, "destinations", return_value=rows), patch.object(vc, "controls", return_value=(0,1,2)), \
             patch.object(vc, "say"), patch.object(vc, "press", side_effect=[0,1,2]), \
             patch.object(vc, "record_audio"), patch.object(vc, "local_agent_workspace", return_value=Path("/tmp/project")), \
             patch.object(vc, "transcribe", return_value="hello"), patch.object(vc, "send_to_shell") as send:
            vc.session(device)
            self.assertEqual(send.call_args.kwargs["pane_id"], "pane2")
            self.assertTrue(send.call_args.kwargs["read_reply"])
            with self.assertRaises(vc.DeliveryError):
                with patch.object(vc, "local_agent_workspace", return_value=None):
                    send.call_args.kwargs["verify_agent"]()
