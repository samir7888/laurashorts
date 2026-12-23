"""Pick the part of a clip that tells the whole story: setup -> payoff -> reaction.
Short sources are kept whole. Long ones are trimmed around the motion/loudness peak, with both ends
moved to a shot change (or a quiet moment) so nothing starts or stops mid-action."""
import re, subprocess
import numpy as np
from . import config
from .sources import probe

ANA_FPS = 10


def _smooth(x, n):
    n = max(int(n), 1)
    return np.convolve(x, np.ones(n) / n, mode="same")


def _z(x):
    return (x - x.mean()) / (x.std() + 1e-9)


def _signals(path, w, h, has_a):
    """-> (motion, loudness), one value per 0.1s."""
    fh = max(int(64 * h / w) // 2 * 2, 2)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={ANA_FPS},scale=64:{fh},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    n = len(raw) // (64 * fh)
    fr = np.frombuffer(raw[: n * 64 * fh], np.uint8).reshape(n, fh, 64).astype(np.float32)
    motion = np.concatenate([[0], np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))]) if n > 2 else np.zeros(1)
    loud = np.zeros_like(motion)
    if has_a:
        a = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                            "-f", "s16le", "-"], capture_output=True).stdout
        x = np.frombuffer(a[: len(a) // 2 * 2], np.int16).astype(np.float32) / 32768
        hop = 8000 // ANA_FPS
        m = len(x) // hop
        if m:
            rms = np.sqrt((x[: m * hop].reshape(m, hop) ** 2).mean(1))
            loud[: min(m, len(loud))] = rms[: len(loud)]
    return motion, loud


def already_ranked(path, title=""):
    """True for someone else's ranking video: their title and list would show up under ours.
    Looks at the source title, then for a black title bar with lettering at the top of the picture."""
    if re.search(r"\brank(ing|ed)?\b|\btop\s*\d+\b", title or "", re.I):
        return True
    dur, *_ = probe(path)
    hits = 0
    for part in (0.2, 0.5, 0.8):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{dur * part:.2f}", "-i", str(path), "-frames:v", "1",
                              "-vf", "crop=iw:ih*0.15:0:0,scale=180:48", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        if len(raw) != 180 * 48 * 3:
            continue
        value = np.frombuffer(raw, np.uint8).reshape(-1, 3).max(axis=1)
        black, lettering = (value < 30).mean(), (value > 180).mean()
        hits += bool(black > 0.6 and lettering > 0.03)  # a plain letterbox has no lettering
    return hits >= 2


def shot_changes(path):
    """Timestamps (seconds) of hard cuts inside a source."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-an", "-vf",
                          "scale=160:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"],
                         capture_output=True, text=True, errors="replace").stderr
    return [float(t) for t in re.findall(r"pts_time:([0-9.]+)", err)]


def _boundary(want, lo, hi, cuts, loud):
    """Best edit point in [lo, hi]: a shot change near `want`, else a quiet moment near it."""
    near = [c for c in cuts if lo <= c <= hi]
    if near:
        return min(near, key=lambda c: abs(c - want))
    i, j = int(lo * ANA_FPS), min(int(hi * ANA_FPS) + 1, len(loud))
    if j <= i:
        return float(np.clip(want, lo, hi))
    t = np.arange(i, j) / ANA_FPS
    cost = _z(loud)[i:j] + 0.35 * np.abs(t - want)
    return float(t[int(np.argmin(cost))])


def best_window(path, target=None, min_s=None, max_s=None):
    """-> (start, length) in seconds."""
    target = target or config.CLIP_SECONDS
    min_s = min_s or config.MIN_CLIP_SECONDS
    max_s = max_s or config.MAX_CLIP_SECONDS
    dur, w, h, has_a = probe(path)
    if dur <= max_s + 0.3:
        return 0.0, min(dur, max_s)
    motion, loud = _signals(path, w, h, has_a)
    cuts = shot_changes(path)
    sig = _smooth(_z(motion), 4) + 0.7 * _smooth(_z(loud), 3)
    for c in cuts:  # a cut looks like a huge motion spike; it is not a payoff
        i = int(c * ANA_FPS)
        sig[max(i - 3, 0): i + 4] = sig.min()
    sig[:3] = sig.min()
    sig[-3:] = sig.min()
    peak = int(np.argmax(sig)) / ANA_FPS

    want = float(np.clip(peak - 0.65 * target, 0, dur - target))
    lo = max(peak - (max_s - 2.0), 0.0)
    hi = max(min(peak - 2.0, dur - min_s), lo)   # keep at least 2s of setup
    start = 0.0 if lo == 0 and want < 1.5 else _boundary(want, lo, hi, cuts, loud)
    lo_end = min(max(start + min_s, peak + 2.0), dur)   # and 2s of aftermath
    hi_end = max(min(start + max_s, dur), lo_end)
    end = _boundary(start + target, lo_end, hi_end, cuts, loud)
    return float(start), float(min(end - start, max_s, dur - start))
