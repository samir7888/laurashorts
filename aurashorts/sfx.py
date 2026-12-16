"""Synthesised sound effects (numpy only) - no downloads, no licensing issues."""
import numpy as np

SR = 44100
_rng = np.random.default_rng(7)


def _t(d):
    return np.arange(int(SR * d)) / SR


def _lowpass_sweep(x, f0, f1):
    """One-pole low-pass whose cutoff sweeps f0 -> f1 (gives the 'whoosh' motion)."""
    n = len(x)
    cut = np.geomspace(f0, f1, n)
    a = 1 - np.exp(-2 * np.pi * cut / SR)
    y = np.zeros(n)
    s = 0.0
    for i in range(n):
        s += a[i] * (x[i] - s)
        y[i] = s
    return y


def whoosh(d=0.38):
    n = _rng.standard_normal(int(SR * d))
    y = _lowpass_sweep(n, 250, 7000)
    y = y - _lowpass_sweep(n, 60, 200) * 0.5
    t = np.linspace(0, 1, len(y))
    env = np.sin(np.pi * t ** 0.8) ** 1.5
    y = y * env
    return y / (np.abs(y).max() + 1e-9) * 0.55


def pop(d=0.14):
    t = _t(d)
    f = 900 * np.exp(-t * 14) + 220
    y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 28)
    return y * 0.6


def impact(d=0.7):
    t = _t(d)
    f = 120 * np.exp(-t * 9) + 38
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 6.5)
    crack = _lowpass_sweep(_rng.standard_normal(len(t)), 5000, 900) * np.exp(-t * 40)
    y = np.tanh(1.8 * (body + 0.5 * crack))
    return y * 0.85


def riser(d=0.9):
    n = _rng.standard_normal(int(SR * d))
    y = _lowpass_sweep(n, 200, 9000)
    t = np.linspace(0, 1, len(y))
    return y / (np.abs(y).max() + 1e-9) * (t ** 2.2) * 0.5


def ding(d=1.0):
    t = _t(d)
    y = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * k)
            for f, a, k in [(1318.5, 1.0, 4.5), (1975.5, 0.5, 6), (2637, 0.35, 8)])
    return y / 2.0 * 0.6


# ---------------------------------------------------------------- background music
def _kick(d=0.18):
    """808-style kick: pitched sine with fast pitch drop + noise transient."""
    t = _t(d)
    freq = 180 * np.exp(-t * 28) + 42
    body = np.sin(2 * np.pi * np.cumsum(freq) / SR)
    env = np.exp(-t * 14)
    click = _rng.standard_normal(len(t)) * np.exp(-t * 120) * 0.3
    y = np.tanh(2.2 * (body * env + click))
    fade = int(0.008 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    return y * 0.9


def _snare(d=0.22):
    """Clap/snare: noise burst + tonal body."""
    t = _t(d)
    noise = _rng.standard_normal(len(t))
    # bandpass noise (200-6kHz simulated via two one-poles)
    hi = _lowpass_sweep(noise, 6000, 3000)
    lo = _lowpass_sweep(noise, 200, 400)
    tone = np.sin(2 * np.pi * 220 * t) * np.exp(-t * 30)
    env = np.exp(-t * 18)
    y = (hi - lo + tone * 0.4) * env
    fade = int(0.006 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    return y / (np.abs(y).max() + 1e-9) * 0.65


def _hihat(d=0.045, open_=False):
    """Closed or open hi-hat: filtered noise with fast decay."""
    t = _t(d if not open_ else 0.14)
    noise = _rng.standard_normal(len(t))
    y = _lowpass_sweep(noise, 10000, 7000)
    env = np.exp(-t * (12 if open_ else 55))
    y = y * env
    fade = int(0.004 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    return y / (np.abs(y).max() + 1e-9) * (0.28 if not open_ else 0.18)


def _bass_note(freq=55.0, d=0.22):
    """Sub-bass note: sine + small harmonic."""
    t = _t(d)
    env = np.exp(-t * 7)
    y = (np.sin(2 * np.pi * freq * t) * 0.85
         + np.sin(2 * np.pi * freq * 2 * t) * 0.15) * env
    fade = int(0.012 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    return np.tanh(y * 1.6) * 0.8


# BPM grid for the looping beat track
_BPM = 140
_BEAT = 60.0 / _BPM          # seconds per beat
_BAR = _BEAT * 4             # 4/4 time

# Bass line: root-fifth-root-flat7 pattern (semitone offsets from A1=55Hz)
_BASS_NOTES = [0, 7, 0, 10, 0, 7, 3, 5]   # played over 2 bars
_BASS_ROOT = 55.0            # A1


def _semitone(root, n):
    return root * (2 ** (n / 12))


def make_bg_music(duration: float, seed: int = 0) -> np.ndarray:
    """
    Synthesise a looping hype beat (kick, snare, hi-hats, bass) that fills `duration` seconds.
    Returns a (N, 2) float32 stereo array normalised to peak ~0.5.
    seed shifts the bass pattern so successive runs can vary.
    """
    rng2 = np.random.default_rng(seed + 42)
    n_samples = int(duration * SR) + SR
    buf = np.zeros(n_samples, np.float32)

    kick_snd = _kick()
    snare_snd = _snare()
    hh_snd = _hihat(open_=False)
    hh_open = _hihat(open_=True)

    def _place(snd, t_sec, gain=1.0):
        i = int(t_sec * SR)
        j = min(i + len(snd), n_samples)
        buf[i:j] += snd[:j - i].astype(np.float32) * gain

    t = 0.0
    bar_idx = 0
    while t < duration:
        # --- kick pattern: beats 1, 2.5-ish, 3  (trap flavour)
        _place(kick_snd, t,                gain=1.0)
        _place(kick_snd, t + _BEAT * 1.5,  gain=0.75)
        _place(kick_snd, t + _BEAT * 2,    gain=0.90)
        _place(kick_snd, t + _BEAT * 3.5,  gain=0.65)

        # --- snare on 2 & 4
        _place(snare_snd, t + _BEAT,       gain=0.9)
        _place(snare_snd, t + _BEAT * 3,   gain=0.9)

        # --- 16th-note hi-hats with velocity variation
        for step in range(16):
            st = t + step * _BEAT / 4
            if step % 4 == 2:          # open hat on the "&" of each beat
                _place(hh_open, st, gain=rng2.uniform(0.6, 0.9))
            else:
                _place(hh_snd,  st, gain=rng2.uniform(0.5, 1.0))

        # --- bass line (two bars = 8 notes, one per half-beat)
        for i, semi in enumerate(_BASS_NOTES):
            note_t = t + i * _BEAT / 2
            freq = _semitone(_BASS_ROOT, (semi + (bar_idx % 4 == 3) * 3))  # subtle modulation
            bass = _bass_note(freq, d=min(_BEAT * 0.42, 0.26))
            _place(bass, note_t, gain=0.95)

        t += _BAR
        bar_idx += 1

    # soft-knee limiter + stereo spread
    buf = np.tanh(buf * 1.1)
    # slight stereo width via a tiny delay on one channel
    delay = int(0.0007 * SR)
    left = buf.copy()
    right = np.roll(buf, delay)
    right[:delay] = 0
    stereo = np.stack([left, right], axis=1).astype(np.float32)
    peak = np.abs(stereo).max() + 1e-9
    return stereo / peak * 0.50


BANK = {"whoosh": whoosh, "pop": pop, "impact": impact, "riser": riser, "ding": ding}


class Timeline:
    """Stereo float buffer you drop sounds onto at given seconds."""

    def __init__(self, duration):
        self.buf = np.zeros((int(SR * duration) + SR, 2), dtype=np.float32)
        self.cache = {}

    def add(self, name, at, gain=1.0):
        if name not in self.cache:
            self.cache[name] = BANK[name]().astype(np.float32)
        s = self.cache[name] * gain
        i = max(int(at * SR), 0)
        j = min(i + len(s), len(self.buf))
        self.buf[i:j] += s[: j - i, None]

    def mix_audio(self, audio, at):
        i = int(at * SR)
        j = min(i + len(audio), len(self.buf))
        self.buf[i:j] += audio[: j - i]
