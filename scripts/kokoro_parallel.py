"""One-shot CKE Kokoro workers. Read JSON from stdin, stream checked WAVs in order."""

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import fcntl
import hashlib
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import wave


def plan(config):
    from version.v8.tts.prepare_kokoro_accessibility_text import prepare, TextPlanError

    try:
        prepared = prepare(
            sys.stdin.read(), Path(config), Path(sys.argv[3]), technical_mode="natural"
        )
    except TextPlanError:
        print(json.dumps({"error": "TextPlanError"}))
        return
    print(
        json.dumps(
            {
                k: prepared[k]
                for k in ("chunks", "bundle_manifest_sha256", "source_text")
            }
        )
    )


def render(bundle):
    request = json.load(sys.stdin)
    chunks = request["chunks"]
    digest = hashlib.sha256((bundle / "bundle_manifest.json").read_bytes()).hexdigest()
    if digest != request["bundle_manifest_sha256"] or not 1 <= len(chunks) <= 256:
        raise ValueError("Incompatible Kokoro plan")
    source_hash = hashlib.sha256(request["source_text"].encode()).hexdigest()

    def emit(kind, **fields):
        print(
            json.dumps(
                dict(type=kind, id=request["id"], source_sha256=source_hash, **fields)
            ),
            flush=True,
        )

    ids = [c["phoneme_ids"] for c in chunks]
    if any(
        not 3 <= len(row) <= 48 or not all(type(i) is int and 0 <= i < 256 for i in row)
        for row in ids
    ):
        raise ValueError("Invalid phonemes")
    free = queue.Queue()
    with ExitStack() as stack:
        lock = stack.enter_context((bundle / ".reader.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        work = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        n = min(len(chunks), 6)
        workers = []
        for _ in range(n):
            p = subprocess.Popen(
                [bundle / "native-kokoro-dispatch", bundle, "--session"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            workers.append(p)
            stack.callback(p.wait)
            stack.callback(p.kill)
        for p in workers:
            if p.stdout.readline().strip() != "READY\tloads=1":
                raise RuntimeError("Worker startup failed")
            free.put(p)

        def run(index):
            p = free.get()
            path = work / f"{index}.wav"
            try:
                print(
                    "RUN",
                    path,
                    index + 7,
                    ",".join(map(str, ids[index])),
                    sep="\t",
                    file=p.stdin,
                    flush=True,
                )
                result = p.stdout.readline().strip().split("\t")
                if (
                    len(result) != 3
                    or result[0] != "WAV_READY"
                    or result[2] != str(path)
                ):
                    raise ValueError("Unexpected output")
                with wave.open(str(path)) as wav:
                    if wav.getparams()[:3] != (1, 2, 24000) or wav.getnframes() != int(
                        result[1]
                    ):
                        raise ValueError("Invalid WAV")
                return path, int(result[1])
            finally:
                free.put(p)

        emit("started")
        offset = 0
        with ThreadPoolExecutor(n) as pool:
            try:
                for i, (path, count) in enumerate(pool.map(run, range(len(chunks)))):
                    raw = path.read_bytes()
                    span = {
                        k: chunks[i][k]
                        for k in ("index", "source_start", "source_end", "source_text")
                    }
                    emit(
                        "chunk",
                        **span,
                        audio_start_sample=offset,
                        audio_end_sample=offset + count,
                        samples=count,
                        wav_base64=base64.b64encode(raw).decode(),
                        wav_sha256=hashlib.sha256(raw).hexdigest(),
                    )
                    offset += count
            finally:
                for p in workers:
                    p.kill()
        emit("complete", total_chunks=len(chunks), samples=offset)


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        plan(sys.argv[2])
    else:
        render(Path.home() / ".local/share/linuxutilities/kokoro-1063")
