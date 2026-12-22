"""Balance punctuation and padding at verified Kokoro boundaries, preserving raw recordings."""

import os
import re
import wave

import numpy as np

RATE = 24000
FRAME = RATE // 200  # 5 ms
GUARD = 25 * 24
FADE = 4 * 24


def gap_ms(words):
    tail = words.rstrip().rstrip("\"'”’)]}").rstrip()
    if tail.endswith(("...", "…")):
        return 600
    if re.search(r"\b(?:Mr|Mrs|Ms|Dr|Prof|e\.g|i\.e|vs)\.$", tail, re.I):
        return 50
    if tail.endswith((".", "?", "!")):
        return 510
    if tail.endswith((";", ":", "—", "–")):
        return 310
    if tail.endswith(","):
        return 210
    return 50


def padding(samples):
    """Only contiguous quiet frames at the edges qualify. Leave ambiguous clips alone."""
    frames = len(samples) // FRAME
    if frames < 20:
        return 0, 0
    blocks = samples[: frames * FRAME].reshape(frames, FRAME).astype(np.float32)
    # Conservative -60 dBFS RMS threshold with an additional peak guard.
    active = np.flatnonzero(
        (np.mean(blocks * blocks, axis=1) > 32**2)
        | (np.max(np.abs(blocks), axis=1) > 96)
    )
    if not len(active):
        return 0, 0
    return int(active[0]) * FRAME, int(frames - 1 - active[-1]) * FRAME


def trims(left, right, target):
    # Never lengthen an already short pause or remove the consonant guards.
    a, b = max(0, left - GUARD), max(0, right - GUARD)
    excess = min(a + b, max(0, left + right - target))
    cut = min(a, max(excess - b, excess // 2))
    return cut, excess - cut


def smooth(source, cues, output):
    """Return a playback-only WAV and updated (seconds, phrase) pairs."""
    if len(cues) < 2 or os.environ.get("ANTSHIV_RAW_PAUSES") == "1":
        return source, cues
    with wave.open(str(source)) as audio:
        if audio.getparams()[:3] != (1, 2, RATE):
            return source, cues
        pcm = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
    offsets = [round(t * RATE) for t, _ in cues] + [len(pcm)]
    if offsets[0] or any(a >= b for a, b in zip(offsets, offsets[1:])):
        raise ValueError("Invalid Kokoro phrase timing")
    clips = [pcm[a:b] for a, b in zip(offsets, offsets[1:])]
    edges = [padding(clip) for clip in clips]
    start = [0] * len(clips)
    end = [0] * len(clips)
    silence = [0] * len(clips)
    for i in range(len(clips) - 1):
        target = gap_ms(cues[i][1]) * 24
        # Only add time at actual punctuation and between audible clips.
        # A quiet clip has no reliable onset or release.
        if target > 2 * GUARD and all(np.any((x > 96) | (x < -96))
                                      for x in clips[i:i+2]):
            silence[i] = max(0, target - edges[i][1] - edges[i+1][0])
        end[i], start[i + 1] = trims(
            edges[i][1], edges[i + 1][0], target
        )
    adjusted = []
    ramp = np.linspace(0, 1, FADE)
    with wave.open(str(output), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for i, clip in enumerate(clips):
            data = clip[start[i] : len(clip) - end[i]].copy()
            if start[i]:
                data[:FADE] = data[:FADE] * ramp
            if end[i]:
                data[-FADE:] = data[-FADE:] * ramp[::-1]
            adjusted.append((out.getnframes() / RATE, cues[i][1]))
            out.writeframesraw(data.tobytes())
            if silence[i]:
                out.writeframesraw(bytes(2 * silence[i]))
    return output, adjusted
