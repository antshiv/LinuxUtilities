#!/usr/bin/env python3
"""Offline desktop intent experiment using the installed CKE FP32 CPU kernels."""
import argparse
import ctypes as ct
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


def train(library, output):
    # X is binary bag-of-words plus one constant bias feature.
    labels = list(EXAMPLES)
    def split(index):
        return [(phrase, i) for i, name in enumerate(labels) for phrase in EXAMPLES[name][index].split("|")]
    training, evaluation = split(0), split(1)
    vocab = sorted({word for phrase, _ in training for word in tokens(phrase)})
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
    for step in range(1,101):
        logits = matmul(x,w)
        delta, loss = np.empty_like(logits), np.empty(1,dtype=np.float32)
        engine.softmax_cross_entropy_loss(logits,y,len(x),len(labels),delta,loss)
        grad = matmul(xt,delta)
        engine.adamw_update_f32(grad,w,m,v,w.size,.04,.9,.999,1e-8,.01,step)
    predictions = matmul(features(evaluation),w).argmax(axis=1)
    correct = 0
    for (phrase,expected),predicted in zip(evaluation,predictions):
        if expected == predicted:
            correct += 1
        else:
            print(f"Miss: {phrase!r} → {labels[predicted]} (expected {labels[expected]})")
    if output:
        np.savez(output,weights=w,labels=labels,vocabulary=vocab)
    print(f"{len(training)} training phrases, {len(labels)} intents, {w.size} FP32 parameters; "
          f"{correct}/{len(evaluation)} held-out written phrases correct. Final training loss {loss[0]:.4f}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library",type=Path,default=Path.home()/"Workspace/C-Kernel-Engine/build/libckernel_engine.so")
    parser.add_argument("--output",type=Path,help="Save vocabulary, labels and trained weights as an NPZ")
    args=parser.parse_args()
    train(args.library,args.output)
