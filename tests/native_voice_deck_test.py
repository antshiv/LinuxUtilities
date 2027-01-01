import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import utility_deck as deck
import voice_native as voice


class NativeVoice(unittest.TestCase):
    def test_no_unmanaged_service(self):
        with patch.object(voice.native_engines, 'discover', return_value=([], '', '')):
            self.assertEqual(voice.selection(), [])
        with patch.object(voice.subprocess, 'check_output',
                          return_value='LISTEN 0 4096 0.0.0.0:8888 *:* users:(("x",pid=2,fd=4))'):
            with self.assertRaises(ValueError):
                voice.listener('2')

    def test_changed_worker_rejects_and_never_sends(self):
        p = voice.native_engines.Package('one','/test','One','')
        with patch.object(voice,'active',return_value=(p,'123')), patch.object(voice.http.client,'HTTPConnection') as http:
            self.assertEqual(voice.selection()[0][0], 'native:one')
            with self.assertRaises(ValueError):
                voice.transcribe('two', ROOT/'tests/asr/calendar.wav')
            http.assert_not_called()

    def test_loopback_identity_and_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = voice.native_engines.Package('one',tmp,'One','')
            spec = dict(max_bytes=1048576, max_frames=448000, sample_rate=16000,
                        post='/v1/audio/transcriptions', language_required=True, languages=['en'])
            (Path(tmp)/'manifest.json').write_text(json.dumps(dict(http=spec)))
            with patch.object(voice,'active',return_value=(p,'123')), patch.object(voice,'listener',return_value=18086), \
                    patch.object(voice.http.client,'HTTPConnection') as http, patch.object(voice.uuid,'uuid4') as uuid:
                import wave
                self.assertEqual(voice.duration_limit("one"), 27)
                silence = Path(tmp)/"quiet.wav"
                with wave.open(str(silence), "wb") as wav:
                    wav.setparams((1, 2, 16000, 0, "NONE", ""))
                    wav.writeframes(bytes(64000))
                with self.assertRaisesRegex(ValueError, "Silent"):
                    voice.transcribe("one", silence)
                http.assert_not_called()
                uuid.return_value.hex = 'note'
                response = http.return_value.getresponse.return_value
                response.status = 200
                response.getheader.return_value = 'note'
                body = dict(id='note',complete=True,finish_reason='stop',text='ok')
                for change in [{'id':'other'}, {'complete':False}, {'text':' '}, {'finish_reason':'limit'}]:
                    response.read.return_value = json.dumps({**body, **change})
                    with self.assertRaises(ValueError):
                        voice.transcribe('one', ROOT/'tests/asr/calendar.wav')
                response.read.return_value = json.dumps(body)
                self.assertEqual(voice.transcribe('one', ROOT/'tests/asr/calendar.wav')[0], 'ok')
                self.assertEqual(http.return_value.request.call_args.args[1], spec['post']+'?language=en')
                self.assertEqual(http.call_args.args[0], '127.0.0.1')


class Deck(unittest.TestCase):
    def test_page_media_and_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data/'pages').mkdir()
            (data/'build/bin').mkdir(parents=True)
            (data/'build/bin/linux_control_center').touch()
            with patch.object(deck, 'ROOT', data), patch.object(deck, 'render') as render:
                deck.refresh(data)
                self.assertEqual(render.call_count, 32)
                page = data/'pages/LinuxUtilities.json'
                x = json.loads(page.read_text())
                self.assertEqual(len(x['keys']), 32)
                for key in x['keys'].values():
                    self.assertTrue(key['states']['0']['media']['path'].endswith('.png'))
                x['keys']['0x0']['states']['0']['actions'] = []
                page.write_text(json.dumps(x))
                with self.assertRaises(ValueError):
                    deck.refresh(data)
                self.assertEqual(json.loads(page.read_text()), x)
            modules = {}
            for name in ('ActionBase','ActionHolder','PluginBase'):
                modules['src.backend.PluginManager.'+name] = types.SimpleNamespace(**{name:object})
            scope = {}
            with patch.dict(sys.modules,modules):
                exec((data/'plugins'/deck.ID/'main.py').read_text(),scope)
            key = scope['UtilityKey']()
            key.action_id = deck.ID+'::key12'
            with patch('subprocess.Popen') as launch, patch('time.monotonic',side_effect=[0,2,3,3.1]):
                key.on_key_down()
                key.on_key_up()
                self.assertEqual(launch.call_count,1)
                self.assertIn('notify-send',launch.call_args.args[0])
                launch.return_value.wait.return_value = 1
                key.on_key_down()
                key.on_key_up()
                self.assertIn('wpctl',launch.call_args_list[1].args[0])
