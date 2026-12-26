"""Private, idle-expiring CKE Whisper worker pair for local dictation."""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import wave

IDLE_SECONDS = 180
MAX_PCM = 28 * 16000 * 2


@contextmanager
def engine(cke, run, work):
    sys.path.insert(0, str(cke/"version/v8/scripts"))
    import run_whisper_v8 as runner
    enc, dec = run/"encoder", run/"decoder"
    env = runner._worker_environment(json.loads((enc/"config.json").read_text()))
    workers = []
    def decode(path, scratch=work):
        return runner._run_segment(
            argparse.Namespace(language="en", task="transcribe", max_tokens=224, timestamps=False),
            common=[], encoder_dir=enc, decoder_dir=dec, wav_path=path, temp=scratch,
            index=0, window_start_frame=0, worker_env=env, full_features=None,
            frontend_report=None, encoder_worker=workers[0], decoder_worker=workers[1])
    try:
        for role, folder in [("encoder", enc), ("decoder", dec)]:
            workers.append(runner._PersistentWorker(role, folder, env, 60))
        yield decode
    finally:
        runner._close_persistent_workers(workers)


def address(cke, run):
    base = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home()/".cache")
    folder = base/"linuxutilities-asr"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if folder.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("ASR runtime directory must be private")
    # Replaced libraries, weights and scripts must never share a warm engine.
    key = hashlib.sha256()
    for p in [Path(__file__), cke/"version/v8/scripts/run_whisper_v8.py"] + [
            run/role/file for role in ("encoder", "decoder")
            for file in ("config.json", "weights.bump", "libmodel.so", "libckernel_engine.so")]:
        st = p.stat()
        key.update(str((p.resolve(), st.st_ino, st.st_mtime_ns, st.st_size)).encode())
    return folder/(key.hexdigest()[:20]+".sock")


def receive(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)


def serve(listener, cke, run):
    # Only sample bytes cross this socket. No client paths, commands or pickle.
    with listener, tempfile.TemporaryDirectory(dir=Path(listener.getsockname()).parent) as tmp:
        work = Path(tmp)
        with engine(cke, run, work) as decode:
            listener.settimeout(IDLE_SECONDS)
            while True:
                try:
                    client, _ = listener.accept()
                except socket.timeout:
                    return
                with client:
                    client.settimeout(IDLE_SECONDS)
                    try:
                        client.sendall(b"R")
                        while True:
                            size = int.from_bytes(receive(client, 4), "big")
                            if not 0 < size <= MAX_PCM or size % 2:
                                break
                            pcm = receive(client, size)
                            with tempfile.TemporaryDirectory(dir=work) as scratch:
                                path = Path(scratch)/"window.wav"
                                with wave.open(str(path), "wb") as wav:
                                    wav.setparams((1, 2, 16000, 0, "NONE", ""))
                                    wav.writeframes(pcm)
                                payload = json.dumps(decode(path, Path(scratch))).encode()
                            client.sendall(len(payload).to_bytes(4, "big")+payload)
                            del pcm, payload
                    except (EOFError, ConnectionError, socket.timeout):
                        continue


def connect(cke, run):
    addr = address(cke, run)
    with addr.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(1.5)
        try:
            try:
                sock.connect(str(addr))
            except (FileNotFoundError, ConnectionRefusedError):
                addr.unlink(missing_ok=True)
                with socket.socket(socket.AF_UNIX) as listener:
                    listener.bind(str(addr))
                    os.chmod(addr, 0o600)
                    listener.listen(2)
                    subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                                      str(listener.fileno()), str(cke), str(run)],
                                     pass_fds=(listener.fileno(),), start_new_session=True, cwd=addr.parent,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                    sock.connect(str(addr))
            if receive(sock, 1) != b"R":
                raise ValueError("Invalid worker handshake")
            sock.settimeout(60)
            return sock
        except BaseException:
            sock.close()
            raise


@contextmanager
def decoder(cke, run, work):
    sock = None
    if os.environ.get("VOICE_KEEP_WARM", "1") != "0":
        try:
            sock = connect(cke, run)
        except (OSError, EOFError, ValueError):
            pass
    if sock is None:
        with engine(cke, run, work) as decode:
            yield decode
        return

    with sock:
        def exchange(path):
            with wave.open(str(path)) as wav:
                pcm = wav.readframes(wav.getnframes())
            sock.sendall(len(pcm).to_bytes(4, "big")+pcm)
            size = int.from_bytes(receive(sock, 4), "big")
            if not 0 < size <= 8 * 1024 * 1024:
                raise ValueError("Invalid worker response")
            return json.loads(receive(sock, size))
        # If the resident process expires during a long pause or disappears,
        # retry this exact window once with isolated local workers.
        with ExitStack() as fallback:
            isolated = None
            def decode(path):
                nonlocal isolated
                if isolated is None:
                    try:
                        return exchange(path)
                    except (OSError, EOFError, ValueError):
                        sock.close()
                        isolated = fallback.enter_context(engine(cke, run, work))
                return isolated(path)
            yield decode


if __name__ == "__main__":
    os.umask(0o077)
    listener = socket.socket(fileno=int(sys.argv[1]))
    endpoint = Path(listener.getsockname())
    inode = endpoint.stat().st_ino
    try:
        serve(listener, Path(sys.argv[2]), Path(sys.argv[3]))
    finally:
        # Leave a replacement endpoint alone if another worker already took over.
        with endpoint.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if endpoint.exists() and endpoint.stat().st_ino == inode:
                endpoint.unlink()
