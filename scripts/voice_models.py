"""Install opt-in ASR runtimes and verify CKE window reports."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile
import time
import wave

HOME = Path(os.getenv("VOICE_HOME", "~/.local/share/linuxutilities/voice")).expanduser().resolve()
NAMES = {"parakeet": "Parakeet TDT v3", "cohere": "Cohere Transcribe",
         "cohere-nano": "Cohere 2 Nano", "cohere-2": "Cohere 2 (2B)"}
KEYS = dict(zip("1234", NAMES))
V2 = ("cohere-nano", "cohere-2")
SOURCES = {
    "parakeet": ("nvidia/parakeet-tdt-0.6b-v3", "541d1f99c6b0c3cd0b11a95167540bb8edefd82b"),
    "cohere": ("cstr/cohere-transcribe-03-2026-GGUF", "77234fcd7f77d271e5fc57f14fb05f260275558c"),
    "cohere-nano": ("CohereLabs/cohere-transcribe-2.0-nano", "5c711e69110b7a9759876fe2e1ad4d831ab7bdc8"),
    "cohere-2": ("CohereLabs/cohere-transcribe-2.0", "48365bd792a8542f8a833ee468c261106a9dc80d"),
}
GGUF = "cohere-transcribe.gguf"
DNNL = "80afa71049cd69a3df32adcccb623b12cd7baa22"


def ready(key):
    out = HOME/"engines"/key
    try:
        stamp = json.loads((out/"ready.json").read_text())
        if stamp["source"] != list(SOURCES[key]) or not (HOME/"cke/.venv/bin/python").exists():
            return False
        return bool(stamp["files"]) and all((out/f).stat().st_size == size for f, size in stamp["files"].items())
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return False


def installed():
    return {k: name for k, name in KEYS.items() if ready(name)}


def preflight(key):
    if key in V2:
        if "avx512_bf16" not in Path("/proc/cpuinfo").read_text().split():
            raise ValueError("This Cohere 2 build needs AVX-512 BF16. Use connect with a compatible host.")
        try:
            ctypes.CDLL(os.getenv("CK_SLEEF_LIBRARY", "libsleef.so.3")).Sleef_expf16_u10
        except (OSError, AttributeError) as exc:
            raise ValueError("Cohere 2 needs libsleef3 with AVX-512 support") from exc
        if not shutil.which("cmake"):
            raise ValueError("Install cmake to build oneDNN for Cohere 2")


def build(cke, key, out):
    extra = []
    target = "build-voice"
    libs = ["libckernel_engine.so", "libckernel_audio.so"]
    if key in V2:
        target += "-v2"
        libs[1] = "libckernel_tokenizer.so"
        src, dest = HOME/"onednn", HOME/"dnnl-build"
        if not (src/".git").exists():
            sp.run(["git", "clone", "--depth=1", "--branch", "v3.12",
                    "https://github.com/uxlfoundation/oneDNN.git", src], check=True)
        if sp.check_output(["git", "-C", src, "rev-parse", "HEAD"], text=True).strip() != DNNL:
            raise ValueError("Unexpected oneDNN revision")
        sp.run(["cmake", "-S", src, "-B", dest, "-DCMAKE_BUILD_TYPE=Release",
                "-DDNNL_BUILD_TESTS=OFF", "-DDNNL_BUILD_EXAMPLES=OFF", "-DONEDNN_BUILD_GRAPH=OFF",
                "-DDNNL_CPU_RUNTIME=OMP", "-DDNNL_ENABLE_PRIMITIVE=MATMUL"], check=True)
        sp.run(["cmake", "--build", dest, "-j4"], check=True)
        extra = ["USE_ONEDNN=1", f"DNNL_INC={src}/include -I{dest}/include", f"DNNL_LIB={dest}/src"]
    sp.run(["make", "-j2", "BUILD_DIR="+target, "USE_NATIVE=" if extra else "USE_NATIVE=1",
            "CK_ENABLE_OPENMP=1", *extra, *(target+"/"+lib for lib in libs)], cwd=cke, check=True)
    for lib in libs:
        shutil.copy2(cke/target/lib, out/lib)


def convert(cke, key, src, out):
    def run(script, *args):
        sp.run([cke/".venv/bin/python", cke/"version/v8/scripts"/script, *args], cwd=cke, check=True)
    if key == "cohere":
        digest = hashlib.sha256()
        with (src/GGUF).open("rb") as f:
            for block in iter(lambda: f.read(2**20), b""):
                digest.update(block)
        if digest.hexdigest() != "f38225c97dd8185823167cd5107370cda4bf7f77e5042cae7e254f1e6dabced4":
            raise ValueError("Unexpected Cohere GGUF checksum")
        (out/GGUF).symlink_to(src/GGUF)
        return
    manifest = out/("manifest.json" if key in V2 else "weights_manifest.json")
    run("convert_safetensors_to_bump_v8.py", "--checkpoint", src, "--arch",
        "cohere_asr_v2" if key in V2 else "parakeet_tdt", "--output", out/"weights.bump",
        "--manifest-out", manifest, "--config-out", out/"config.json")
    for name in ("processor_config", "tokenizer", "tokenizer_config", "generation_config"):
        shutil.copy2(src/(name+".json"), out)
    if key in V2:
        run("build_ir_v8.py", "--manifest", manifest, "--mode", "prefill", "--context-len", "128",
            "--output", out/"ir1.json", "--layout-output", out/"layout.json", "--lowered-output",
            out/"lowered.json", "--call-output", out/"call.json", "--manifest-map-output",
            out/"weights_manifest.map", "--init-output", out/"init.json")
        run("codegen_v8.py", "--ir", out/"call.json", "--layout", out/"layout.json", "--output", out/"model_v8.c")
        sp.run(["gcc", "-shared", "-fPIC", "-O3", "-march=native", "-Iinclude", "-Iversion/v8/src",
                out/"model_v8.c", "version/v8/src/ckernel_model_load_v8.c", "-o", out/"libmodel.so",
                "-L"+str(out), "-lckernel_engine", "-lckernel_tokenizer", "-Wl,-rpath,$ORIGIN",
                "-lm", "-fopenmp"], cwd=cke, check=True)


def install(key):
    cke, src, out = HOME/"cke", HOME/"models"/key, HOME/"engines"/key
    repo, rev = SOURCES[key]
    print(f"Downloading https://huggingface.co/{repo} @ {rev[:9]}", flush=True)
    sp.run([cke/".venv/bin/python", "-c",
            "from huggingface_hub import snapshot_download; import sys; "
            "snapshot_download(sys.argv[1],revision=sys.argv[2],local_dir=sys.argv[3],"
            "allow_patterns=['*.json','model.safetensors','cohere-transcribe.gguf'],max_workers=3)",
            repo, rev, src], check=True)
    out.mkdir(parents=True, exist_ok=True)
    (out/"ready.json").unlink(missing_ok=True)
    (out/GGUF).unlink(missing_ok=True)
    build(cke, key, out)
    convert(cke, key, src, out)
    sample = cke/"version/v8/test_assets/parakeet_tdt_0_6b_v3/2086-149220-0033.wav"
    text = decode(sample, key)[1]["transcript_text"]
    if not {"wish", "eyes", "portrait"} <= set(re.findall("[a-z]+", text.lower())):
        raise ValueError(f"Speech check failed for {key}: {text}")
    stamp = dict(source=SOURCES[key], cke=sp.check_output(["git", "-C", cke, "rev-parse", "HEAD"],
                                                         text=True).strip(),
                 files={p.name: p.stat().st_size for p in out.iterdir() if p.is_file() and p.name != "ready.tmp"})
    tmp = out/"ready.tmp"
    tmp.write_text(json.dumps(stamp))
    tmp.replace(out/"ready.json")
    print(NAMES[key], "passed the CKE speech check.")


def transcript(key, report, frames):
    ok = report["status"] == "pass"
    if key in V2:
        ok = (ok and report["covered_samples"] == frames and report["chunks"]
              and all(c["eos_reached"] is True for c in report["chunks"]))
    elif key == "parakeet":
        ok = ok and report["checks"]["source_coverage_exact"] and report["source_coverage"]["complete"]
    elif key == "cohere":
        ok = report["status"] == "PASS" and report["decode"]["eos"] is True
        report = report["decode"]
    else:
        raise ValueError("Unknown model")
    if not ok or not isinstance(report["transcript"], str):
        raise ValueError("Incomplete transcription")
    return report["transcript"].strip()


def decode(path, key, cancelled=None):
    start = time.monotonic()
    with wave.open(str(path)) as f:
        frames = f.getnframes()
        if f.getparams()[:3] != (1, 2, 16000) or not 0 < frames <= 448000 or len(f.readframes(frames)) != frames*2:
            raise ValueError("Expected up to 28 seconds of mono 16 kHz PCM")
    out, cke = HOME/"engines"/key, HOME/"cke"
    args = ["--engine", out/"libckernel_engine.so", "--audio-lib", out/"libckernel_audio.so"]
    if key == "parakeet":
        script = "run_parakeet_long_audio_v8.py"
        args += ["--model", out, "--wav", path]
    elif key == "cohere":
        script = "run_cohere_transcribe_native_v8.py"
        args += ["--model", out/GGUF, "--audio", path, "--decode"]
    elif key in V2:
        script = "run_cohere_asr_v2_generated_long_v8.py"
        args = ["--runtime-dir", out, "--audio", path, "--kv-cache"]
    else:
        raise ValueError("Unknown model")
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1")
    env.setdefault("CK_NUM_THREADS", str(min(os.cpu_count() or 1, 8)))
    env.setdefault("OMP_NUM_THREADS", env["CK_NUM_THREADS"])
    env.setdefault("CK_SLEEF_LIBRARY", "libsleef.so.3")
    with tempfile.TemporaryDirectory() as d:
        report = Path(d)/"report.json"
        cmd = [cke/".venv/bin/python", cke/"version/v8/scripts"/script, *args, "--output", report]
        with sp.Popen(cmd, cwd=d, stdout=sp.DEVNULL, env=env) as process:
            try:
                while process.poll() is None:
                    if cancelled and cancelled.is_set():
                        raise ValueError("Transcription cancelled")
                    if time.monotonic()-start >= 100:
                        raise sp.TimeoutExpired(cmd, 100)
                    try:
                        process.wait(timeout=.1)
                    except sp.TimeoutExpired:
                        continue
                if process.returncode:
                    raise sp.CalledProcessError(process.returncode, cmd)
            finally:
                if process.poll() is None:
                    process.kill()
        text = transcript(key, json.loads(report.read_text()), frames)
    return (dict(model=NAMES[key], seconds=round(time.monotonic()-start, 3)),
            dict(transcript_text=text, stop="eos"))


def server_catalog(default, whisper):
    families = {"parakeet": "parakeet_tdt", "cohere": "cohere_transcribe",
                "cohere-nano": "cohere_asr_v2", "cohere-2": "cohere_asr_v2"}
    entries = {k: dict(family=families[k], directory=str(HOME/"engines"/k))
               for k in installed().values()}
    if whisper:
        entries["whisper"] = dict(family="whisper", encoder=str(HOME/"run/encoder"),
                                  decoder=str(HOME/"run/decoder"))
    if default not in entries:
        raise ValueError("Requested default is not installed")
    return dict(default=default, models=entries)
