"""Read-only, standard-library snapshot. Also runs over a linked SSH session."""
import http.client
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time


def get(port, path):
    # Only known local services. Never use environment proxies or follow redirects.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.6)
    try:
        conn.request("GET", path)
        reply = conn.getresponse()
        if reply.status == 200:
            obj = json.loads(reply.read(65536))
            if isinstance(obj, dict):
                return obj
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        pass
    finally:
        conn.close()
    return {}


def name(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:96]


def installed_cke():
    """Match the installation locations used by Voice and the AI Lab."""
    home = Path.home()
    kit = Path(os.getenv("VOICE_HOME") or home / ".local/share/linuxutilities/voice")
    cke = Path(os.getenv("LINUXUTILS_CKE_ROOT") or home / "Workspace/C-Kernel-Engine")
    run = Path(os.getenv("LINUXUTILS_WHISPER_RUN_DIR") or kit / "run")
    legacy = home / ".local/share/voice-cke/current"
    cache = home / ".cache/ck-engine-v8/models"
    if any(all((folder / role / "libmodel.so").is_file() for role in ("encoder", "decoder"))
           for folder in (run, legacy, cache / "whisper-base-local")):
        yield "Whisper ASR"
    if all((kit / path).is_file() for path in (
        "tts/bin/python", "kokoro/config.json", "built/checked",
        "built/bundle/native-kokoro-dispatch", "built/bundle/64/generated.so"
    )):
        yield "Kokoro TTS"
    for relative, label, required in (
        ("indra", "Indra Tiny OCR", ("python/bin/python", "assets/det.onnx", "assets/rec.onnx")),
        ("qwen", "Qwen2 decode and summaries", ("qwen.gguf", "run/weights.bump", "run/libmodel.so")),
        ("tabpfn", "TabPFN v1 tables", ("bundle/classify", "bundle/weights.arena")),
    ):
        folder = kit / "capabilities" / relative
        if all((folder / f).is_file() for f in ("verified", *required)):
            yield label
    vision = cache / "Qwen--Qwen3-VL-8B-Instruct-GGUF"
    engine = Path(os.getenv("CKE_ROOT") or home / "Workspace/C-Kernel-Engine")
    if all(p.is_file() for p in (
        engine / ".venv/bin/python", engine / "version/v8/scripts/run_multimodal_bridge_v8.py",
        vision / "Qwen3VL-8B-Instruct-Q4_K_M.gguf", vision / "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf",
    )):
        yield "Qwen3-VL OCR"
    if not shutil.which("nm"):
        return
    for folder in (cke / "build", run / "encoder", legacy / "encoder"):
        lib = folder / "libckernel_engine.so"
        if not lib.is_file():
            continue
        try:
            listing = subprocess.check_output(["nm", "-D", "--defined-only", str(lib)],
                                              text=True, stderr=subprocess.DEVNULL, timeout=1)
            symbols = {line.split()[-1] for line in listing.splitlines() if line.strip()}
            if {"gemm_nn_simd", "softmax_cross_entropy_loss", "adamw_update_f32"} <= symbols:
                yield "CKE intent training"
                return
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def services():
    models, workloads, jobs = [], [], []
    health = get(8080, "/v1/health")
    if health.get("mode") == "live" and health.get("inference") is True:
        workloads.append("CKE · Text generation")
        items = get(8080, "/v1/models").get("data")
        if isinstance(items, list):
            for item in items[:16]:
                model = name(item.get("id")) if isinstance(item, dict) else ""
                if model:
                    models.append("CKE · " + model)
    for port, task in ((8110, "Speech recognition"), (8111, "Speech synthesis")):
        info = get(port, "/health")
        if info.get("ready") is not True or not info.get("service_instance_id"):
            continue
        workloads.append("CKE · " + task)
        # The default model and model catalog are not residency reports.
        resident = name(info.get("resident_model")) or name(info.get("loaded_model"))
        caps = info.get("capabilities")
        if not resident and isinstance(caps, dict) and caps.get("resident") is True:
            if caps.get("schema") == "cke.whisper.capabilities.v1":
                resident = name(info.get("model")) or "Whisper"
        if resident:
            models.append("CKE · " + resident)
        if info.get("busy") is True:
            jobs.append({"task": task, "service": "CKE"})
    items = get(11434, "/api/ps").get("models")
    if isinstance(items, list):
        workloads.append("Ollama · Inference")
        for item in items[:16]:
            model = name(item.get("name")) if isinstance(item, dict) else ""
            if model:
                models.append("Ollama · " + model)
    for program, task in (("blender", "Blender rendering"), ("ffmpeg", "Video encoding"),
                          ("tesseract", "OCR")):
        if shutil.which(program):
            workloads.append(task)
    return models, workloads, jobs


def training_progress(args):
    if "--progress" not in args:
        return {}
    try:
        path = Path(args[args.index("--progress") + 1])
        if not path.is_absolute() or path.name != "metrics.jsonl":
            return {}
        with open(path, "rb", opener=lambda p, flags: os.open(
                p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid():
                return {}
            stream.seek(max(0, meta.st_size - 8192))
            lines = stream.read(8192).split(b"\n")
        # Ignore a partial write and don't project from stale or finished jobs.
        point = json.loads(lines[-2])
        step, total, seconds = int(point["step"]), int(point["steps"]), float(point["seconds"])
        if not 0 < step <= total or not math.isfinite(seconds):
            return {}
        result = {"step": step, "total": total}
        if 1 < step < total and seconds >= 1 and 0 <= time.time() - meta.st_mtime < 30:
            estimate = seconds * (total - step) / step
            if 0 < estimate < 365 * 86400:
                result["eta"] = math.ceil(estimate)
        return result
    except (IndexError, KeyError, ValueError, TypeError, OSError, OverflowError, RecursionError):
        return {}


def processes():
    """Report recognized work for this account, never arguments or filenames."""
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            exe = (proc / "comm").read_text().strip()
            if exe not in ("blender", "ffmpeg", "tesseract") and not exe.startswith("python"):
                continue
            args = (proc / "cmdline").read_bytes().decode(errors="replace").split("\0")
            task, progress = None, {}
            if exe == "blender" and set(args) & {"-a", "-f", "--render-anim", "--render-frame"}:
                task = "Blender render"
            elif exe == "ffmpeg":
                task = "FFmpeg media processing"
            elif exe == "tesseract":
                task = "OCR"
            elif exe.startswith("python") and len(args) > 1:
                script = Path(args[1]).name
                if script == "train_voice_intents.py":
                    task = "CKE · Intent training"
                    progress = training_progress(args)
                elif script == "run_multimodal_bridge_v8.py":
                    task = "CKE · Vision inference"
            if task:
                yield dict(task=task, pid=int(proc.name), **progress)
        except (OSError, ValueError):
            continue


def snapshot():
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable"):
            memory[key] = int(value.split()[0]) * 1024
    gpus = []
    if shutil.which("nvidia-smi"):
        try:
            result = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.free,memory.total",
                 "--format=csv,noheader,nounits"], timeout=3, text=True, stderr=subprocess.DEVNULL)
            for line in result.splitlines():
                gpu, free, total = line.rsplit(",", 2)
                gpus.append(f"{name(gpu)} · {int(free)/1024:.1f} / {int(total)/1024:.1f} GiB free")
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    models, workloads, jobs = services()
    jobs.extend(processes())
    workloads.extend(installed_cke())
    return dict(version=1, cpu=len(os.sched_getaffinity(0)), total=memory["MemTotal"],
                available=memory["MemAvailable"], gpus=gpus[:16], models=models,
                workloads=workloads, jobs=jobs[:64])


if __name__ == "__main__":
    print(json.dumps(snapshot(), allow_nan=False))
