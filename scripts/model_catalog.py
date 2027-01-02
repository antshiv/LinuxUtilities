"""Curated capabilities of the CKE release pinned by LinuxUtilities."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import voice_models


@dataclass(frozen=True)
class Model:
    group: str
    name: str
    task: str
    ram: int = 0
    disk: int = 0
    runner: str = ""


# GiB values are conservative recommendations for CPU builds, not measured limits.
MODELS = {
    "whisper": Model(
        "ASR", "Whisper Base", "English dictation and live captions", 4, 7, "voice"
    ),
    "tiny": Model("ASR", "TinyASR Zipformer", "Live English dictation on a small CPU", 2, 2, "native"),
    "parakeet": Model(
        "ASR",
        voice_models.NAMES["parakeet"],
        "Transcribe short and long recordings",
        8,
        10,
        "voice",
    ),
    "cohere": Model(
        "ASR", voice_models.NAMES["cohere"], "speech recognition", 12, 12, "voice"
    ),
    "cohere-nano": Model(
        "ASR",
        voice_models.NAMES["cohere-nano"],
        "speech recognition",
        12,
        12,
        "voice",
    ),
    "cohere-2": Model(
        "ASR", voice_models.NAMES["cohere-2"], "2B transcription", 16, 18, "voice"
    ),
    "whisper-large": Model(
        "ASR", "Whisper Large v3", "Recorded speech · CKE reference tests"
    ),
    "kokoro": Model(
        "TTS", "Kokoro 82M", "Desktop reader and spoken replies", 6, 10, "voice"
    ),
    "phonon": Model(
        "TTS", "Phonon 31M", "Read bounded English sentences into WAV audio"
    ),
    "qwen-tts": Model(
        "TTS", "Qwen3-TTS", "Speech synthesis"
    ),
    "ming": Model("TTS", "Ming3 TTS 0.5B", "Generate speech from text"),
    "indra": Model(
        "OCR",
        "Indra Tiny",
        "Printed Latin images and PDF pages to Markdown",
        4,
        3,
        "indra",
    ),
    "ocria": Model("OCR", "OCRia Nano", "Detect and read upright Latin text"),
    "unlimited": Model("OCR", "Baidu Unlimited-OCR", "Recognize text and page layout"),
    "qwen-vl": Model(
        "OCR",
        "Qwen3-VL 8B",
        "Read screen regions · separate vision and language weights",
    ),
    "qwen": Model(
        "Decode",
        "Qwen2 0.5B Instruct",
        "Local text generation · 1,024 token context",
        6,
        6,
        "qwen",
    ),
    "gemma": Model("Decode", "Gemma 3 270M IT", "Short instruction prompts"),
    "qwen35": Model(
        "Decode", "Qwen3.5 35B-A3B", "High-memory workstation", 48, 50
    ),
    "embedding": Model(
        "Embeddings",
        "Qwen2 token vectors",
        "Inspect dequantized token embeddings · not sentence similarity",
        6,
        6,
        "qwen",
    ),
    "bert": Model(
        "Embeddings", "Kokoro BERT", "Token, position and type embeddings for speech"
    ),
    "digest": Model(
        "Digestion",
        "Qwen2 document digest",
        "Summarize short pasted text with the shared Qwen2 decoder",
        6,
        6,
        "qwen",
    ),
    "docling": Model(
        "Digestion", "Granite Docling", "Convert visual document structure to markup"
    ),
    "tabpfn": Model(
        "Tables",
        "PriorLabs TabPFN v1",
        "Classify numeric tables · 12 labeled rows and 3 queries",
        6,
        5,
        "tabpfn",
    ),
    "smol": Model(
        "Robotics",
        "SmolVLA",
        "Offline SO100 observation replay · 50 six-axis action rows",
    ),
    "reki": Model(
        "Robotics", "Kyutai REKI", "Prepared LIBERO camera inputs and action schedule"
    ),
    "cosmos": Model(
        "Robotics",
        "NVIDIA Cosmos Policy",
        "DROID offline replay · RGB, instructions and robot state",
    ),
    "lingbot": Model(
        "Robotics", "LingBot-VLA 2.0", "RoboTwin action denoiser · offline component"
    ),
    "clef": Model(
        "Decisions", "Cloudflare Clef 2", "Train a decision head on numeric features"
    ),
    "strands": Model(
        "Decisions", "Strands", "Typed answers from structured JSON questions"
    ),
}


def resources(home):
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v, *_ = line.split()
        if k in ("MemTotal:", "MemAvailable:"):
            values[k] = int(v) / 2**20
    total, free = values["MemTotal:"], values["MemAvailable:"]
    # Respect the effective memory limit inside containers.
    try:
        cgroup = Path("/sys/fs/cgroup")
        cap = int((cgroup / "memory.max").read_text()) / 2**30
        total = min(total, cap)
        free = min(
            free, max(0, cap - int((cgroup / "memory.current").read_text()) / 2**30)
        )
    except (ValueError, OSError):
        pass
    root = home
    while not root.exists() and root != root.parent:
        root = root.parent
    return {
        "ram": total,
        "available": free,
        "disk": shutil.disk_usage(root).free / 2**30,
        "threads": len(os.sched_getaffinity(0)),
    }


def assess(key, host, download=True):
    model = MODELS[key]
    if not model.runner:
        reason = "No automated installer in this release."
        if model.ram and host["ram"] < model.ram:
            reason += f" This model may exceed local memory. Recommended RAM is {model.ram} GiB."
        return "Preview", reason
    if key == "indra" and not (
        shutil.which("python3.12") or (Path.home() / ".local/bin/python3.12").is_file()
    ):
        return "Blocked", "Indra requires Python 3.12 with venv support."
    if download:
        missing = [cmd for cmd in ("git", "make", "gcc") if not shutil.which(cmd)]
        if missing:
            return "Blocked", "Install build tools first – " + ", ".join(missing)
    if key in voice_models.NAMES:
        try:
            voice_models.preflight(key)
        except (OSError, ValueError) as e:
            return "Blocked", str(e)
    if key == "kokoro" and not {"avx2", "fma"}.issubset(
        Path("/proc/cpuinfo").read_text().split()
    ):
        return "Blocked", "Kokoro requires AVX2 and FMA."
    if download and host["disk"] < model.disk:
        return "Blocked", f"Allow {model.disk} GiB free disk space for setup."
    if host["ram"] < model.ram * 0.75:
        return (
            "Blocked",
            f"Too little RAM for a practical local run. Try a node with {model.ram} GiB.",
        )
    if host["available"] < model.ram or host["threads"] < 4:
        return (
            "Caution",
            f"Recommended {model.ram} GiB available RAM and 4 CPU threads. Close other tasks or use a larger node.",
        )
    return "Ready", ""
