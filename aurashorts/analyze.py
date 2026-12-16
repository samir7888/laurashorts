"""Find the 'payoff' moment of a clip: where motion + loudness spike. Window is placed so the
peak lands ~65% in (setup -> payoff), which is what makes fail clips land."""
import subprocess
import numpy as np
from . import config
from .sources import probe


def _smooth(x, n):
    n = max(int(n), 1)
    return np.convolve(x, np.ones(n) / n, mode="same")


def _z(x):
    return (x - x.mean()) / (x.std() + 1e-9)


def best_window(path, seconds):
    dur, w, h, has_a = probe(path)
    if dur <= seconds + 0.3:
        return 0.0, min(dur, seconds)
    ana_fps = 10
    # motion: tiny gray frames
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={ana_fps},scale=64:-2,format=gray",
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    fh = int(64 * h / w) // 2 * 2
    n = len(raw) // (64 * fh)
    fr = np.frombuffer(raw[: n * 64 * fh], np.uint8).reshape(n, fh, 64).astype(np.float32)
    motion = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2)) if n > 2 else np.zeros(1)
    motion = np.concatenate([[0], motion])
    # loudness: RMS per 0.1s
    loud = np.zeros_like(motion)
    if has_a:
        a = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                            "-f", "s16le", "-"], capture_output=True).stdout
        x = np.frombuffer(a, np.int16).astype(np.float32) / 32768
        hop = 800
        m = len(x) // hop
        if m:
            rms = np.sqrt((x[: m * hop].reshape(m, hop) ** 2).mean(1))
            loud[: min(m, len(loud))] = rms[: len(loud)]
    sig = _smooth(_z(motion), 4) + 0.7 * _smooth(_z(loud), 3)
    # ignore the first/last 0.3s (fades, black frames)
    sig[: 3] = sig.min()
    sig[-3:] = sig.min()
    peak_t = int(np.argmax(sig)) / ana_fps
    start = peak_t - 0.65 * seconds
    start = float(np.clip(start, 0, max(dur - seconds, 0)))
    return start, min(seconds, dur - start)
