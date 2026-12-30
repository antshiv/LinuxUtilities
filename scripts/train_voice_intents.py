#!/usr/bin/env python3
"""Offline desktop intent experiment using the installed CKE FP32 CPU kernels."""
import argparse
import ctypes as ct
import json
import time
from pathlib import Path
import re

import numpy as np


# Each row keeps training phrases separate from the evaluation phrases.
EXAMPLES = {
    "window": ("window two|select window four|go to window five|move to another window", "please select window nine|window number seven"),
    "shell": ("shell six|select shell two|go to shell one|choose a different shell", "please go to shell four|shell number nine"),
    "tabs": ("open three tabs|create a tab|new terminal tab|add two tabs", "give me another tab|create five tabs"),
    "terminal": ("open terminator|launch terminator|new terminator window|start terminal emulator", "please launch terminator|open the terminal emulator"),
    "ssh": ("ssh to p3|connect to p3|open an ssh connection|remote login to p3", "please connect over ssh|login on p3"),
    "codex": ("start codex|begin a codex session|launch the coding agent|open codex", "give me a codex session|launch codex please"),
    "summary": ("read summary|summarize this pane|give a spoken summary|read the latest status", "tell me the latest status|summary please"),
    "dictate": ("dictate|record my request|start dictation|send a voice note", "record a voice request|begin dictation please"),
    "stop": ("stop listening|quit voice control|exit the listener|stop the microphone", "please stop listening|exit voice control"),
}


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def evaluate(weights, labels, vocab):
    """Score any saved classifier on the same current written test set."""
    records = []
    for expected, pair in EXAMPLES.items():
        for phrase in pair[1].split("|"):
            words = set(tokens(phrase))
            records.append((phrase, expected, [float(word in words) for word in vocab] + [1.]))
    logits = np.asarray([r[2] for r in records], dtype=np.float32) @ weights
    if not np.isfinite(logits).all():
        raise ValueError("Invalid model scores")
    logits -= logits.max(axis=1, keepdims=True)
    expected = [list(labels).index(r[1]) for r in records]
    loss = np.log(np.exp(logits).sum(axis=1)) - logits[np.arange(len(records)), expected]
    misses = [f"{phrase} → {labels[i]} (expected {action})"
              for (phrase, action, _), i in zip(records, logits.argmax(axis=1)) if labels[i] != action]
    return dict(correct=len(records)-len(misses), total=len(records), validation=float(loss.mean()),
                misses=misses, parameters=int(weights.size))


def train(library, output, extra=(), steps=100, rate=.04, progress=None):
    if not 10 <= steps <= 1000 or not .0001 <= rate <= .1:
        raise ValueError("Invalid training settings")
    # X is binary bag-of-words plus one constant bias feature.
    labels = list(EXAMPLES)
    def split(index):
        return [(phrase, i) for i, name in enumerate(labels) for phrase in EXAMPLES[name][index].split("|")]
    training, evaluation = split(0), split(1)
    held_out = {tuple(tokens(phrase)) for phrase, _ in evaluation}
    for phrase, label in extra:
        if tuple(tokens(phrase)) in held_out:
            raise ValueError("Evaluation phrase in training data")
        training.append((phrase, labels.index(label)))
    vocab = sorted({word for phrase, _ in training for word in tokens(phrase)})
    if len(training) * (len(vocab)+1) > 4_000_000:
        raise ValueError("Too many phrase features for this classifier. Use a smaller snapshot.")
    def features(data):
        rows = []
        for phrase, _ in data:
            words = set(tokens(phrase))
            rows.append([float(word in words) for word in vocab] + [1.])
        return np.array(rows, dtype=np.float32)
    x = features(training)
    y = np.array([i for _, i in training], dtype=np.int32)
    w = np.zeros((x.shape[1], len(labels)), dtype=np.float32)
    m, v = np.zeros_like(w), np.zeros_like(w)
    engine = ct.CDLL(str(library))
    f = np.ctypeslib.ndpointer(dtype=np.float32, flags="C_CONTIGUOUS")
    engine.gemm_nn_simd.argtypes = [f,f,ct.c_void_p,f,ct.c_int,ct.c_int,ct.c_int]
    engine.softmax_cross_entropy_loss.argtypes = [f,np.ctypeslib.ndpointer(dtype=np.int32),ct.c_int,ct.c_int,f,f]
    engine.adamw_update_f32.argtypes = [f,f,f,f,ct.c_size_t,*([ct.c_float]*5),ct.c_int]
    for fn in (engine.gemm_nn_simd, engine.softmax_cross_entropy_loss, engine.adamw_update_f32):
        fn.restype = None
    def matmul(a,b):
        c = np.empty((len(a),b.shape[1]),dtype=np.float32)
        engine.gemm_nn_simd(a,b,None,c,len(a),b.shape[1],a.shape[1])
        return c
    xt = np.ascontiguousarray(x.T)
    history = []
    start = time.monotonic()
    for step in range(1,steps+1):
        logits = matmul(x,w)
        delta, loss = np.empty_like(logits), np.empty(1,dtype=np.float32)
        engine.softmax_cross_entropy_loss(logits,y,len(x),len(labels),delta,loss)
        grad = matmul(xt,delta)
        engine.adamw_update_f32(grad,w,m,v,w.size,rate,.9,.999,1e-8,.01,step)
        if progress and (step == 1 or step == steps or step % max(1,steps//40)==0):
            metrics = evaluate(w,labels,vocab)
            # Align the plotted training and validation losses after the update.
            engine.softmax_cross_entropy_loss(matmul(x,w),y,len(x),len(labels),delta,loss)
            sample = dict(step=step, steps=steps, loss=float(loss[0]),
                          accuracy=metrics["correct"]/metrics["total"]*100,
                          validation=metrics["validation"], seconds=time.monotonic()-start,
                          samples=len(training), rate=rate)
            history.append(sample)
            print(json.dumps(sample,allow_nan=False), file=progress,flush=True)
    predictions = matmul(features(evaluation),w).argmax(axis=1)
    correct = 0
    for (phrase,expected),predicted in zip(evaluation,predictions):
        if expected == predicted:
            correct += 1
        else:
            print(f"Miss: {phrase!r} → {labels[predicted]} (expected {labels[expected]})")
    if output:
        np.savez(output,weights=w,labels=labels,vocabulary=vocab,history=json.dumps(history))
    print(f"{len(training)} training phrases, {len(labels)} intents, {w.size} FP32 parameters; "
          f"{correct}/{len(evaluation)} held-out written phrases correct. Final training loss {loss[0]:.4f}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library",type=Path,default=Path.home()/"Workspace/C-Kernel-Engine/build/libckernel_engine.so")
    parser.add_argument("--snapshot",type=Path)
    parser.add_argument("--personal", action="store_true", help="Include approved AI Lab intent examples")
    parser.add_argument("--output",type=Path,help="Save vocabulary, labels and trained weights as an NPZ")
    parser.add_argument("--steps",type=int,default=100)
    parser.add_argument("--rate",type=float,default=.04)
    parser.add_argument("--progress",type=Path)
    args=parser.parse_args()
    extra = []
    if args.snapshot:
        from dataset_store import training_rows
        extra=training_rows(args.snapshot)
    elif args.personal:
        from ai_lab_data import examples
        extra = [(r["text"], r["original"]) for r in examples("intent")]
    if args.progress:
        with args.progress.open("w") as stream:
            train(args.library,args.output,extra,args.steps,args.rate,stream)
    else:
        train(args.library,args.output,extra,args.steps,args.rate)
