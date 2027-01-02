"""Run fixed, verified model recipes. No commands or weights come from the UI."""

import fcntl
import hashlib
import json
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

import cke_source
from model_catalog import MODELS, assess, resources
from voice_models import HOME

CKE = HOME / "cke"
BASE = HOME / "capabilities"
PY = CKE / ".venv/bin/python"
INDRA = BASE / "indra/python/bin/python"
QURL = "https://huggingface.co/Qwen/Qwen2-0.5B-Instruct-GGUF/resolve/198f08841147e5196a6a69bd0053690fb1fd3857/qwen2-0_5b-instruct-q4_k_m.gguf"
TURL = "https://raw.githubusercontent.com/PriorLabs/TabPFN/bef0cf257f3c4c519a2f8e301e0b81a26ae73aff/tabpfn/models_diff/prior_diff_real_checkpoint_n_0_epoch_42.cpkt"


def fetch(url, target, digest, limit):
    if target.is_file() and target.stat().st_size <= limit:
        h = hashlib.sha256()
        with target.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        if h.hexdigest() == digest:
            return
    print("Downloading", target.name, flush=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        temp = Path(d) / "weights"
        h = hashlib.sha256()
        with urlopen(url, timeout=90) as response, temp.open("wb") as f:
            while chunk := response.read(1024 * 1024):
                if f.tell() + len(chunk) > limit:
                    raise ValueError("Unexpected weight size")
                h.update(chunk)
                f.write(chunk)
                if f.tell() % (16 * 1024 * 1024) == 0:
                    print(f"{f.tell() // 2**20} MiB", flush=True)
        if h.hexdigest() != digest:
            raise ValueError("Weight checksum mismatch")
        temp.replace(target)


def invoke(args, **kwargs):
    return sp.run(args, cwd=CKE, text=True, check=True, **kwargs)


def indra(folder, path, setup):
    if setup and (not INDRA.is_file() or not (folder / "deps").exists()):
        python = shutil.which("python3.12") or str(
            Path.home() / ".local/bin/python3.12"
        )
        sp.run([python, "-m", "venv", INDRA.parent.parent], check=True)
        invoke(
            [
                INDRA,
                "-m",
                "pip",
                "install",
                "numpy",
                "opencv-python-headless",
                "pypdfium2",
                "huggingface_hub",
                "jsonschema",
            ]
        )
        invoke([INDRA, "-m", "pip", "install", "--no-deps", "indra-ocr==1.3.1"])
        (folder / "deps").touch()
    args = [
        INDRA,
        "version/v8/scripts/run_indra_tiny_v8.py",
        "--assets",
        folder / "assets",
        "--json",
    ]
    if setup:
        args += ["--download", "--verify"]
    result = json.loads(invoke([*args, path], stdout=sp.PIPE).stdout)
    text = "\n".join(p["markdown"] for p in result["pages"])
    if result["backbone"] != "cke-generated-c" or (setup and "13.39" not in text):
        raise ValueError("OCR verification failed")
    return text


def tables(folder, path, setup):
    model = folder / "bundle"
    if setup and not all((model / f).is_file() for f in ("classify", "weights.arena")):
        weights = folder / "tabpfn.cpkt"
        fetch(
            TURL,
            weights,
            "3c9aadaeddbf51462af8c0ee4b3ca3c697890f77e92318abbb0821b75261c392",
            150_000_000,
        )
        with tempfile.TemporaryDirectory(dir=folder) as d:
            build = Path(d) / "bundle"
            invoke(
                [
                    folder / "builder/bin/python",
                    "version/v8/tabular/tabpfn_v1.py",
                    weights,
                    build,
                    "--train",
                    "12",
                    "--queries",
                    "3",
                ]
            )
            if model.exists():
                model.rename(Path(d) / "incomplete")
            build.rename(model)
    if setup:
        case = json.loads(
            (CKE / "tests/fixtures/tabpfn_v1/classification.json").read_text()
        )["cases"][0]
        path = folder / "example.txt"
        path.write_text(
            "4 3\n"
            + "".join(
                (str(case["labels"][i]) + " " if i < 12 else "")
                + " ".join(map(str, row))
                + "\n"
                for i, row in enumerate(case["features"])
            )
        )
    text = invoke(
        [model / "classify", model / "weights.arena", path], stdout=sp.PIPE
    ).stdout
    if setup:
        values = [list(map(float, row.split())) for row in text.splitlines()]
        if len(values) != 3 or any(
            len(r) != 3 or max(range(3), key=r.__getitem__) != i
            for i, r in enumerate(values)
        ):
            raise ValueError("Iris classifier check failed")
    print(text)


def qwen(folder, key, prompt):
    weights = folder / "qwen.gguf"
    fetch(
        QURL,
        weights,
        "f0a42bb979ca62b5e61f3bf924ab4b6a40aa091825ee7dcb4039949980ab81a8",
        398_000_000,
    )
    if key == "embedding":
        code = """import sys,gguf,numpy as np
tensor=next(t for t in gguf.GGUFReader(sys.argv[1]).tensors if t.name=='token_embd.weight')
vectors=gguf.quants.dequantize(tensor.data[:8],tensor.tensor_type)
assert np.isfinite(vectors).all()
print('First eight token embeddings',vectors.shape)
print(vectors[:,:8])"""
        invoke([PY, "-c", code, weights])
        return
    if key == "digest":
        prompt = "Summarize this text in two short sentences:\n" + prompt
    print(
        "Preparing the local Qwen2 decoder. The first build can take several minutes.",
        flush=True,
    )
    result = invoke(
        [
            PY,
            "version/v8/scripts/ck_run_v8.py",
            "run",
            weights,
            "--run",
            folder / "run",
            "--context-len",
            "1024",
            "--chat-template",
            "auto",
            "--temperature",
            "0",
            "--max-tokens",
            "96",
            "--prompt=" + prompt,
        ],
        stdout=sp.PIPE,
    )
    response = result.stdout.rpartition("\nResponse:")[2]
    if not response.partition("\n\n")[0].strip():
        raise ValueError("No decoder output")
    print(response.strip())


def marker(key):
    runner = MODELS[key].runner
    return (
        BASE
        / runner
        / {"embedding": "vectors-verified", "digest": "digest-verified"}.get(
            key, "verified"
        )
    )


def verified(key):
    runner = MODELS[key].runner
    folder = BASE / runner
    files = {
        "indra": [
            "python/bin/python",
            "assets/det.onnx",
            "assets/rec.onnx",
            "assets/meta.json",
            "assets/orient.onnx",
            "assets/order.onnx",
            "assets/tsr_rel.onnx",
            "assets/tsr_split.onnx",
        ],
        "tabpfn": ["bundle/classify", "bundle/weights.arena"],
        "qwen": ["qwen.gguf"]
        if key == "embedding"
        else [
            "qwen.gguf",
            "run/libmodel.so",
            "run/libckernel_engine.so",
            "run/weights.bump",
            "run/libckernel_tokenizer.so",
        ],
    }
    try:
        return (
            runner in files
            and marker(key).read_text().strip() == cke_source.REVISION
            and (runner != "qwen" or PY.is_file())
            and all((folder / f).stat().st_size > 0 for f in files[runner])
        )
    except OSError:
        return False


def prepare_runtime(key, build_tools=False):
    cke_source.require_build_tools(key, build_tools)
    modules = {"tabpfn": "torch,numpy", "embedding": "gguf,numpy"}.get(
        key, "gguf,numpy,jsonschema,tokenizers,requests,transformers,PIL,jinja2"
    )
    python = BASE / "tabpfn/builder/bin/python" if key == "tabpfn" else PY
    if not python.exists():
        invoke([sys.executable, "-m", "venv", python.parent.parent])
    if sp.run([python, "-c", "import " + modules], cwd=CKE, stderr=sp.DEVNULL).returncode == 0:
        return
    pip = [python, "-m", "pip", "install"]
    if key == "tabpfn":
        invoke([*pip, "--index-url", "https://download.pytorch.org/whl/cpu", "torch"])
        invoke([*pip, "numpy"])
        return
    packages = ["numpy", "gguf"]
    if key != "embedding":
        packages.extend([
            "jsonschema", "tokenizers==0.22.2", "requests", "safetensors", "tqdm",
            "huggingface_hub", "tiktoken", "transformers", "Pillow", "jinja2",
        ])
    # Fail closed if a future dependency starts requiring the framework.
    with tempfile.NamedTemporaryFile(mode="w") as constraint:
        constraint.write("torch<0\n")
        constraint.flush()
        invoke([*pip, "--constraint", constraint.name, *packages])


def run(key, path=None, prompt=None, build_tools=False):
    model = MODELS[key]
    if model.runner not in ("indra", "tabpfn", "qwen"):
        raise ValueError("No local recipe")
    folder = BASE / model.runner
    setup = not verified(key)
    state, reason = assess(key, resources(HOME), setup)
    if state == "Blocked":
        raise ValueError(reason)
    if setup:
        cke_source.require_build_tools(key, build_tools)
    if path and setup:
        raise ValueError("Run the bundled example first.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (HOME / ".setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cke_source.checkout(CKE)
        if model.runner != "indra" and setup:
            prepare_runtime(key, build_tools)
        if key == "indra":
            print(
                indra(
                    folder,
                    path or CKE / "tests/fixtures/nano_vl_ocr/receipt.png",
                    setup,
                )
            )
        elif key == "tabpfn":
            tables(folder, path, not path)
        else:
            sample = (
                "Write a short greeting for a robotics club."
                if key == "qwen"
                else "The robotics workshop opens at noon on Friday. Bring a laptop. Loaner robots are provided."
            )
            qwen(folder, key, prompt or sample)
        marker(key).write_text(cke_source.REVISION)
