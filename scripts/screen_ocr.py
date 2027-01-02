"""Select a screen region and copy its text using the local CKE v8 bridge."""

import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile

HOME = Path.home()
ENGINE = Path(os.environ.get("CKE_ROOT", HOME / "Workspace/C-Kernel-Engine"))
MODEL = HOME / ".cache/ck-engine-v8/models/Qwen--Qwen3-VL-8B-Instruct-GGUF"
CACHE = HOME / ".cache/linuxutilities/screen-ocr"


def notify(message):
    subprocess.run(["notify-send", "CKE screen OCR", message], check=False)


def qwen_available():
    return all(
        p.is_file()
        for p in (
            ENGINE / ".venv/bin/python",
            ENGINE / "version/v8/scripts/run_multimodal_bridge_v8.py",
            MODEL / "Qwen3VL-8B-Instruct-Q4_K_M.gguf",
            MODEL / "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf",
        )
    )


def default_model():
    """Shared with AI Engines so the displayed route follows the capture path."""
    if qwen_available():
        return "qwen-vl"
    import model_runner

    return "indra" if model_runner.verified("indra") else None


def recognize(image, model=None):
    model = model or default_model()
    if model != "qwen-vl":
        import model_runner

        if model != "indra" or not model_runner.verified("indra"):
            raise ValueError("Install Indra Tiny in AI Engines first")
        return model_runner.indra(model_runner.BASE / "indra", image, False), "complete"
    if not qwen_available():
        raise ValueError(
            "Qwen3-VL weights or bridge missing. Choose another OCR model."
        )
    # Keep only compiled runtimes across requests. The bridge report contains text.
    for name in ("encoder", "decoder"):
        (CACHE / name).mkdir(exist_ok=True)
        (image.parent / name).symlink_to(CACHE / name, target_is_directory=True)
    subprocess.run(
        [
            ENGINE / ".venv/bin/python",
            ENGINE / "version/v8/scripts/run_multimodal_bridge_v8.py",
            "--workdir",
            image.parent,
            "--decoder-gguf",
            MODEL / "Qwen3VL-8B-Instruct-Q4_K_M.gguf",
            "--encoder-gguf",
            MODEL / "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf",
            "--image-path",
            image,
            "--prompt",
            "Transcribe the visible text exactly. Preserve line breaks. Output only the text.",
            "--temperature",
            "0",
            "--max-tokens",
            "384",
            "--decoder-context-len",
            "1024",
            "--image-max-tokens",
            "512",
        ],
        env=dict(
            os.environ,
            CK_NUM_THREADS="8",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
        ),
        cwd=ENGINE,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    report = json.loads((image.parent / "bridge_report.json").read_text())
    if report["status"] != "ok":
        raise ValueError("OCR failed")
    text = report["generated_text"].strip("\n")
    # Qwen sometimes appends an unmatched Markdown fence to plain text.
    if text.endswith("\n```") and text.count("```") == 1:
        text = text[:-4]
    return text, report["generation_stop_reason"]


def shortcut_running():
    """Read only the shortcut's model marker while its process owns the lock."""
    try:
        with (CACHE / "shortcut").open("r") as marker:
            try:
                fcntl.flock(marker, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return marker.read(32).strip()
    except OSError:
        pass
    return ""


def main():
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (CACHE / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return notify("OCR is already running.")
        capture = subprocess.run(
            ["flameshot", "gui", "--raw", "--accept-on-select"], stdout=subprocess.PIPE
        )
        if capture.returncode or not capture.stdout:
            return
        model = default_model()
        if not model:
            return notify("No screen OCR model installed. Open AI Models.")
        notify("Reading selection locally…")
        with (
            tempfile.TemporaryDirectory(prefix="screen-ocr-") as tmp,
            (CACHE / "shortcut").open("w") as marker,
        ):
            marker.write(model)
            marker.flush()
            fcntl.flock(marker, fcntl.LOCK_EX)
            image = Path(tmp) / "selection.png"
            image.write_bytes(capture.stdout)
            text, stop = recognize(image, model)
        if not text.strip():
            return notify("No text detected. Clipboard unchanged.")
        subprocess.run(
            ["xclip", "-selection", "clipboard", "-in", "-target", "UTF8_STRING"],
            input=text.encode(),
            check=True,
        )
        if stop == "max_tokens":
            return notify("Partial text copied. Select a smaller region for the rest.")
        notify("Text copied to clipboard.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        notify(
            "OCR failed. Check Indra Tiny in AI Engines and the desktop capture tools."
        )
        raise
