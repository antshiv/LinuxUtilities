"""Explicit batch dictation on the active LinuxUtilities native worker."""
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
        return [('native:'+package.name, package.title, 'Batch')]
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        return []


def duration_limit(name):
    package, _ = active()
    if name != package.name:
        raise ValueError("Native worker changed. Reopen the picker.")
    http = json.loads((Path(package.path)/"manifest.json").read_bytes())["http"]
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
