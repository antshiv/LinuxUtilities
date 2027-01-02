"""Batch and streaming dictation on the active LinuxUtilities native worker."""
import hashlib
import http.client
import json
from pathlib import Path
import re
import subprocess
import uuid
import wave

import native_engines


def active():
    packages, path, pid = native_engines.discover()
    package = next((p for p in packages if p.usable and p.path == path), None)
    if not package or not pid.isdecimal() or Path('/proc', pid, 'exe').resolve() != Path(path)/'worker':
        raise ValueError('Start a native ASR worker in AI Engine Manager')
    return package, pid


def selection():
    try:
        package, _ = active()
        try:
            spec = json.loads((Path(package.path)/'manifest.json').read_bytes())['http']
            mode = 'Continuous' if continuous(spec) else 'Live' if supports_pcm(spec) else 'Batch'
        except (OSError, KeyError, ValueError, TypeError):
            mode = 'Batch'
        return [('native:'+package.name, package.title, mode)]
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        return []


def duration_limit(name, *, live=False):
    if name.startswith("@"):
        from engine_deploy import preference
        saved = preference()
        if not saved.get("node") or name != "@"+saved["node"]+"/"+saved["name"]:
            raise ValueError("Voice destination changed. Reopen Start+V.")
        return max(1, min(27, int(saved["limit"])))
    package, _ = active()
    if name != package.name:
        raise ValueError("Native worker changed. Reopen the picker.")
    http = json.loads((Path(package.path)/"manifest.json").read_bytes())["http"]
    if live and continuous(http):
        session = PCMSession(name, live_binding(name))
        if continuous(session.spec):
            return 900  # Preserve the desktop safety limit.
    # Leave headroom for capture shutdown and the WAV header.
    seconds = min(http["max_frames"] // http["sample_rate"], (http["max_bytes"] - 128) // 32000)
    if seconds < 2:
        raise ValueError("Native worker limit too short for dictation")
    return seconds - 1


def listener(pid):
    rows = subprocess.check_output(['ss', '-H', '-ltnp'], text=True, timeout=3)
    for row in rows.splitlines():
        if f'pid={pid},' in row:
            match = re.fullmatch(r'127\.0\.0\.1:(\d+)', row.split()[3])
            if match:
                return int(match[1])
    raise ValueError('No managed IPv4 loopback listener')


def transcribe(name, audio):
    if name.startswith("@"):
        from engine_deploy import remote_transcribe
        return remote_transcribe(name, audio)
    package, pid = active()
    if package.name != name:
        raise ValueError('Native selection changed. Nothing sent.')
    manifest = (Path(package.path)/'manifest.json').read_bytes()
    digest = hashlib.sha256(manifest).hexdigest()
    spec = json.loads(manifest)['http']
    with wave.open(str(audio)) as stream:
        if (audio.stat().st_size > spec['max_bytes'] or
                stream.getnframes()*spec['sample_rate'] > spec['max_frames']*stream.getframerate()):
            raise ValueError('Recording exceeds the native worker limit. Nothing sent.')
        if stream.getsampwidth() != 2 or not any(stream.readframes(stream.getnframes())):
            raise ValueError('Silent or unsupported recording. Nothing sent.')
    route = spec['post']
    if spec.get('language_required'):
        if 'en' not in spec['languages']:
            raise ValueError('Worker does not support English')
        route += '?language=en'
    ident = uuid.uuid4().hex
    port = listener(pid)
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=120)
    try:
        conn.connect()
        if listener(pid) != port or active() != (package, pid):
            raise ValueError('Worker changed. Nothing sent.')
        conn.request('POST', route, audio.read_bytes(),
                     {'Content-Type':'audio/wav', 'X-CKE-Request-ID':ident})
        reply = conn.getresponse()
        if reply.status != 200 or reply.getheader('X-CKE-Request-ID') != ident:
            raise ValueError(f'Native ASR request failed ({reply.status})')
        result = json.loads(reply.read(1048576))
    finally:
        conn.close()
    if (result.get('id') != ident or result.get('complete') is not True
            or result.get('finish_reason') != 'stop' or not result.get('text','').strip()):
        raise ValueError('No complete native transcript. Nothing sent.')
    return result['text'].strip(), package.title, digest


def supports_pcm(spec):
    """Only opt in to the cumulative, sequential PCM protocol we understand."""
    return (spec.get('loopback') is True and spec.get('pcm_media') == 'audio/pcm'
            and spec.get('post') == '/v1/audio/transcriptions'
            and spec.get('pcm') == {'channels': 1, 'format': 's16le', 'rate': 16000}
            and spec.get('language_required') is True and 'en' in spec.get('languages', [])
            and spec.get('pcm_sessions', 0) > 0
            and spec.get('chunk_protocol') == dict(first=0, sequence='chunk', flush='final',
                                                   identity='X-CKE-Request-ID', response='cumulative'))


def continuous(spec):
    return supports_pcm(spec) and spec.get('continuous_pcm') == {
        'query': 'continuous=1', 'response': 'cumulative_per_segment', 'rollover': 'preserve_state'}


def live_binding(name):
    if name.startswith("@"):
        return ""
    package, pid = active()
    if package.name != name:
        raise ValueError('Native selection changed. Nothing sent.')
    raw = (Path(package.path)/'manifest.json').read_bytes()
    if supports_pcm(json.loads(raw)['http']):
        return pid + ':' + hashlib.sha256(raw).hexdigest()
    return ''


class PCMSession:
    def __init__(self, name, binding):
        self.package, self.pid = active()
        raw = (Path(self.package.path)/'manifest.json').read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        self.spec = json.loads(raw)['http']
        if (name != self.package.name or binding != self.pid + ':' + self.digest
                or not supports_pcm(self.spec)):
            raise ValueError('Native selection changed. Nothing sent.')
        self.port = listener(self.pid)
        self.ident = uuid.uuid4().hex
        self.segment = None
        self.prefix = self.draft = ''
        self.seq = 0
        self.pending = False
        caps = self.request('/health')
        self.instance = caps.get('service_instance_id')
        if (not self.instance or caps.get('manifest_sha256') != self.digest
                or caps.get('http') != self.spec):
            raise ValueError('Native worker identity mismatch')

    def request(self, path, data=None, cancel=False):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=2 if cancel else 15)
        try:
            conn.connect()
            if (listener(self.pid) != self.port or
                    Path('/proc', self.pid, 'exe').resolve() != Path(self.package.path)/'worker'):
                raise ValueError('Native listener changed')
            conn.request('GET' if data is None else 'POST', path, data,
                         {'Content-Type': 'audio/pcm', 'X-CKE-Request-ID': self.ident, **({'X-CKE-Service-Instance-ID':self.instance} if data is not None else {})})
            reply = conn.getresponse()
            if reply.status != 200 or (data is not None and not cancel and
                                       reply.getheader('X-CKE-Request-ID') != self.ident):
                raise ValueError('Native session rejected')
            return json.loads(reply.read(1048576))
        finally:
            conn.close()

    def send(self, data, final):
        self.pending = True
        pages = continuous(self.spec)
        mode = '&continuous=1' if pages else ''
        path = self.spec['post'] + f'?language=en{mode}&chunk={self.seq}&final={int(final)}'
        obj = self.request(path, data)
        if (obj.get('id') != self.ident or obj.get('service_instance_id') != self.instance
                or type(obj.get('chunk')) is not int or obj.get('chunk') != self.seq or obj.get('complete') is not final
                or obj.get('stop') != ('eos' if final else 'partial')
                or obj.get('finish_reason') != ('stop' if final else 'partial')
                or not isinstance(obj.get('text'), str)):
            raise ValueError('Incomplete or mismatched native transcript')
        text = obj['text']
        if pages:
            segment = obj.get('segment')
            allowed = (0,) if self.segment is None else (self.segment, self.segment+1)
            if type(segment) is not int or segment not in allowed:
                raise ValueError('Invalid native segment sequence')
            if segment != self.segment:
                self.prefix += self.draft
            self.segment, self.draft = segment, text
            text = self.prefix + self.draft
            if len(text) > 1048576:
                raise ValueError('Transcript storage limit reached')
        self.seq += 1
        self.pending = not final
        return text.strip() if final else text

    def cancel(self):
        if self.pending and self.spec.get('cancel') == self.spec['post'] + '/{id}/cancel':
            try:
                self.request(self.spec['cancel'].replace('{id}', self.ident), b'', cancel=True)
            except (ValueError, OSError, subprocess.SubprocessError, http.client.HTTPException):
                pass  # The server also enforces the advertised idle deadline.


def live_transcribe(name, binding, audio, work, finished):
    """The native server owns feature windows, state and cumulative text."""
    import time
    from voice_live import atomic, read_pcm, RATE
    session = PCMSession(name, binding)
    pages = continuous(session.spec)
    limit = min(session.spec['max_frames'], session.spec['max_bytes']//2)
    if limit < 1:
        raise ValueError('Invalid native audio limits')
    chunk = min(limit, RATE * 400 // 1000)
    offset = 0
    started = time.monotonic()
    first_text = None
    max_backlog = 0
    speech = False
    try:
        while True:
            final = finished()
            data = read_pcm(audio, offset, final)
            if not final and len(data) < 2 * min(chunk, RATE * 320 // 1000):
                time.sleep(.025)
                continue
            max_backlog = max(max_backlog, len(data)//2)
            data = data[:2*chunk]
            end = offset + len(data)//2
            if not pages and end > limit:
                raise ValueError('Recording exceeds native session limit')
            speech = speech or any(data)
            if final:
                with wave.open(str(audio)) as source:
                    total = source.getnframes()
                    if total < end or (total > end and not data):
                        raise ValueError('Incomplete capture')
                    final = total == end
                if final and not speech:
                    raise ValueError('No speech detected')
            text = session.send(data, final)
            if text.strip() and first_text is None:
                first_text = time.monotonic() - started
            if final:
                if not text:
                    raise ValueError('Empty native transcript')
                return dict(decoder=dict(transcript_text=text, stop='eos'),
                            native_manifest_sha256=session.digest, model=session.package.title,
                            pcm_chunks=session.seq, pcm_frames=end, continuous=pages,
                            first_text_seconds=first_text, max_read_frames=max_backlog)
            offset = end
            if text or first_text is not None:
                atomic(work/'preview.json', dict(text=text[-2048:], through=end/RATE, stable=False))
    finally:
        session.cancel()
