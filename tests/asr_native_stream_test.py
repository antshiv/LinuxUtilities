"""The recorder is a PCM producer. Only the C worker decides the transcript."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import voice_native as native


class Streaming(unittest.TestCase):
    def test_requires_declared_pcm_protocol(self):
        spec = dict(loopback=True, post='/v1/audio/transcriptions', pcm_media='audio/pcm',
                    pcm_sessions=2, language_required=True, languages=['en'],
                    pcm=dict(channels=1, format='s16le', rate=16000),
                    chunk_protocol=dict(first=0, sequence='chunk', flush='final',
                                        identity='X-CKE-Request-ID', response='cumulative'))
        self.assertTrue(native.supports_pcm(spec))
        for key in spec:
            self.assertFalse(native.supports_pcm({k: v for k, v in spec.items() if k != key}))

    def test_continuous_rollover(self):
        session = object.__new__(native.PCMSession)
        session.seq, session.ident, session.instance = 0, "note", "instance"
        session.segment, session.prefix, session.draft = None, "", ""
        session.spec = dict(loopback=True, post="/v1/audio/transcriptions", pcm_media="audio/pcm",
                            pcm_sessions=2, language_required=True, languages=["en"],
                            pcm=dict(channels=1, format="s16le", rate=16000),
                            chunk_protocol=dict(first=0, sequence="chunk", flush="final",
                                                identity="X-CKE-Request-ID", response="cumulative"),
                            continuous_pcm=dict(query="continuous=1", response="cumulative_per_segment",
                                                rollover="preserve_state"))
        self.assertTrue(native.continuous(session.spec))
        self.assertFalse(native.continuous(dict(session.spec, continuous_pcm={})))

        def send(segment, text, final=False):
            answer = dict(id="note", service_instance_id="instance", chunk=session.seq,
                          complete=final, stop="eos" if final else "partial",
                          finish_reason="stop" if final else "partial", segment=segment, text=text)
            session.request = Mock(return_value=answer)
            result = session.send(b"", final)
            self.assertIn("continuous=1", session.request.call_args.args[0])
            return result

        for invalid in (1, -1, False, None):
            with self.assertRaises(ValueError):
                send(invalid, "bad")
        self.assertEqual(send(0, "an"), "an")
        self.assertEqual(send(0, "a tele"), "a tele")
        self.assertEqual(send(1, "phone"), "a telephone")
        for invalid in (0, 3):
            with self.assertRaises(ValueError):
                send(invalid, "bad")
        self.assertEqual(send(1, "phone."), "a telephone.")
        self.assertEqual(send(2, " hello"), "a telephone. hello")
        self.assertEqual(send(3, "", True), "a telephone. hello")

    def test_reject_stale_and_partial_results(self):
        session = object.__new__(native.PCMSession)
        session.seq, session.ident, session.instance = 1, 'note', 'instance'
        session.spec = {'post': '/asr'}
        answer = dict(id='note', service_instance_id='instance', chunk=1,
                      complete=True, stop='eos', finish_reason='stop', text='hello')
        for change in (dict(id='other'), dict(service_instance_id='other'), dict(chunk=0),
                       dict(complete=False), dict(stop='partial'), dict(finish_reason='length')):
            session.request = Mock(return_value={**answer, **change})
            with self.assertRaises(ValueError):
                session.send(b'', True)
            self.assertEqual(session.seq, 1)
        session.request = Mock(return_value=answer)
        self.assertEqual(session.send(b'', True), 'hello')
        self.assertFalse(session.pending)

    def test_only_new_pcm_and_final_flush(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(native, 'PCMSession') as factory:
            root = Path(temp)
            path = root/'recording.wav'
            session = factory.return_value
            session.spec = dict(max_frames=448000, max_bytes=1048576)
            session.send.side_effect = ['draft', 'draft grows', 'final only']
            pcm = b'\x05\x00' * 5120
            with wave.open(str(path), 'wb') as audio:
                audio.setparams((1, 2, 16000, 0, 'NONE', ''))
                audio.writeframes(pcm)

            def finished():
                if session.send.call_count == 1:
                    with wave.open(str(path), 'wb') as audio:
                        audio.setparams((1, 2, 16000, 0, 'NONE', ''))
                        audio.writeframes(pcm * 2)
                return session.send.call_count == 2

            result = native.live_transcribe('test', 'binding', path, root, finished)
            self.assertEqual([c.args for c in session.send.call_args_list],
                             [(pcm, False), (pcm, False), (b'', True)])
            self.assertEqual(json.loads((root/'preview.json').read_text())['text'], 'draft grows')
            self.assertEqual(result['decoder']['transcript_text'], 'final only')

    def test_disconnect_cancels_and_does_not_publish(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(native, 'PCMSession') as factory:
            root = Path(temp)
            factory.return_value.spec = dict(max_frames=448000, max_bytes=1048576)
            with self.assertRaises(EOFError):
                native.live_transcribe('test', 'binding', root/'file.wav', root, Mock(side_effect=EOFError))
            factory.return_value.cancel.assert_called_once()
            self.assertFalse((root/'complete.json').exists())

    def test_empty_final_never_promotes_an_earlier_draft(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(native, 'PCMSession') as factory:
            root = Path(temp)
            path = root / 'recording.wav'
            with wave.open(str(path), 'wb') as audio:
                audio.setparams((1, 2, 16000, 0, 'NONE', ''))
                audio.writeframes(b'\x05\x00' * 5120)
            session = factory.return_value
            session.spec = dict(max_frames=448000, max_bytes=1048576)
            session.send.side_effect = ['draft', '']
            with self.assertRaisesRegex(ValueError, 'Empty native transcript'):
                native.live_transcribe('test', 'binding', path, root, Mock(side_effect=[False, True]))
            self.assertTrue(path.exists())
            self.assertEqual(json.loads((root/'preview.json').read_text())['text'], 'draft')
            self.assertFalse((root/'complete.json').exists())
