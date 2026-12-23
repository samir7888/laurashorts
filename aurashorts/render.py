"""Frame-accurate compositor. Look = black title bar (white/red/cyan runs) + clip below + left-side ranking list
that fills in as clips play + label pop + punch-zoom + SFX on every cut. No watermark."""
import functools, os, random, subprocess
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from . import config, sfx
from .config import W, H, FPS, TITLE_BAR_H, VIDEO_H

PALETTES = [  # (adjective colour, topic colour) - first is the signature look, others are occasional twists
    (config.RED, config.CYAN), (config.RED, config.CYAN), (config.RED, config.CYAN),
    ((255, 214, 10), (255, 70, 200)), ((255, 120, 0), (70, 255, 130)), ((255, 60, 120), (90, 190, 255)),
]
LX, STEP, LIST_Y = 22, 118, TITLE_BAR_H + 110   # list region origin / slot spacing
ENTRY_W, ENTRY_H = 780, 100


# ---------------------------------------------------------------- fonts / emoji
@functools.lru_cache(maxsize=None)
def font(size):
    f = ImageFont.truetype(str(config.FONT_FILE), size)
    try:
        f.set_variation_by_name("ExtraBold")
    except Exception:  # noqa: BLE001
        pass
    return f


@functools.lru_cache(maxsize=1)
def _emoji_font():
    for p in config.EMOJI_FONT_CANDIDATES:
        if Path(p).exists() and Path(p).stat().st_size > 100_000:
            try:
                return ImageFont.truetype(p, 109)
            except Exception:  # noqa: BLE001
                continue
    print("[render] no colour emoji font found - emojis skipped")
    return None


@functools.lru_cache(maxsize=None)
def emoji_img(ch, size):
    f = _emoji_font()
    if f is None:
        return None
    im = Image.new("RGBA", (200, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), ch.replace("️", ""), font=f, embedded_color=True)
    bb = im.getbbox()
    if not bb:
        return None
    im = im.crop(bb)
    return im.resize((max(1, int(im.width * size / im.height)), size), Image.LANCZOS)


# ---------------------------------------------------------------- static layers
def title_bar(topic, palette):
    adj_c, top_c = palette
    toks = [("Ranking", config.WHITE)] + [(w, adj_c) for w in topic["adj"].split()] + \
           [(w, top_c) for w in topic["topic"].split()] + [(topic["noun"], config.WHITE)]
    img = Image.new("RGB", (W, TITLE_BAR_H), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for size in range(92, 40, -2):
        f = font(size)
        sp = d.textlength(" ", font=f)
        wid = [d.textlength(t, font=f) for t, _ in toks]

        def line_w(a, b):
            return sum(wid[a:b]) + sp * max(b - a - 1, 0)
        best = min(range(1, len(toks)), key=lambda k: max(line_w(0, k), line_w(k, len(toks))))
        if max(line_w(0, best), line_w(best, len(toks))) <= W * 0.9:
            break
    lines = [toks[:best], toks[best:]]
    lh = int(size * 1.22)
    y = TITLE_BAR_H * 0.60 - lh * 0.5 - lh * 0.5 + lh * 0.0
    for li, line in enumerate(lines):
        total = sum(d.textlength(t, font=f) for t, _ in line) + sp * (len(line) - 1)
        x = (W - total) / 2
        cy = y + lh * li + lh / 2
        for t, c in line:
            d.text((x, cy), t, font=f, fill=c, anchor="lm")
            x += d.textlength(t, font=f) + sp
    return np.asarray(img)


def entry_img(rank, label, emoji, dim):
    img = Image.new("RGBA", (ENTRY_W, ENTRY_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f, sw, cy = font(60), 7, ENTRY_H // 2
    num = f"{rank}."
    d.text((14, cy), num, font=f, fill=config.RANK_COLORS.get(rank, config.WHITE) + (255,),
           stroke_width=sw, stroke_fill=(0, 0, 0, 255), anchor="lm")
    if label:
        x = 14 + int(d.textlength(num, font=f)) + 10
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.text((x, cy), label, font=f, fill=(245, 245, 245, 255), stroke_width=sw,
                stroke_fill=(0, 0, 0, 255), anchor="lm")
        em = emoji_img(emoji, 62) if emoji else None
        if em:
            layer.alpha_composite(em, (x + int(ld.textlength(label, font=f)) + 16, cy - em.height // 2))
        if dim:
            a = np.asarray(layer).copy()
            a[..., 3] = (a[..., 3] * config.DIM_ALPHA).astype(np.uint8)
            layer = Image.fromarray(a, "RGBA")
        img.alpha_composite(layer)
    return img


def list_layer(n, shown, skip_rank):
    """shown: {rank: (label, emoji)} already revealed (dimmed). skip_rank = slot being popped in."""
    layer = Image.new("RGBA", (ENTRY_W, n * STEP), (0, 0, 0, 0))
    for r in range(1, n + 1):
        if r == skip_rank:
            continue
        lab, em = shown.get(r, ("", None))
        layer.alpha_composite(entry_img(r, lab, em, dim=True), (0, (r - 1) * STEP + (STEP - ENTRY_H) // 2))
    return layer


def label_img(label, emoji):
    f, sw = font(86), 9
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    tw = int(tmp.textlength(label.upper(), font=f))
    em = emoji_img(emoji, 86) if emoji else None
    wd = tw + (em.width + 20 if em else 0) + 2 * sw + 20
    img = Image.new("RGBA", (wd, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((sw + 10, 75), label.upper(), font=f, fill=(255, 226, 20, 255), stroke_width=sw,
           stroke_fill=(0, 0, 0, 255), anchor="lm")
    if em:
        img.alpha_composite(em, (sw + 10 + tw + 20, 75 - em.height // 2))
    return img


def _scaled(img, s, alpha=1.0):
    w, h = max(1, int(img.width * s)), max(1, int(img.height * s))
    r = img.resize((w, h), Image.BILINEAR)
    if alpha < 1:
        a = np.asarray(r).copy()
        a[..., 3] = (a[..., 3] * alpha).astype(np.uint8)
        r = Image.fromarray(a, "RGBA")
    return r


def _ease_out_back(x, c=1.9):
    x = min(max(x, 0), 1)
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


# ---------------------------------------------------------------- video IO
def _decoder(clip, d):
    ar = None
    from .sources import probe
    _, w, h, _ = probe(clip.path)
    ar = w / h
    area = f"{W}:{VIDEO_H}"
    if ar <= 0.8:  # portrait -> cover
        vf = f"scale={area}:force_original_aspect_ratio=increase,crop={area},fps={FPS},format=rgb24"
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{clip.start:.3f}", "-i", clip.path, "-t", f"{d:.3f}", "-an",
               "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    else:          # landscape/square -> blurred backdrop + fitted foreground
        fc = (f"[0:v]split[a][b];[a]scale={area}:force_original_aspect_ratio=increase,crop={area},"
              f"boxblur=30:5,eq=brightness=-0.18[bg];[b]scale={W}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,"
              f"fps={FPS},format=rgb24[o]")
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{clip.start:.3f}", "-i", clip.path, "-t", f"{d:.3f}", "-an",
               "-filter_complex", fc, "-map", "[o]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=W * VIDEO_H * 3 * 2)


def _clip_audio(clip, d):
    n = int(d * sfx.SR)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{clip.start:.3f}", "-i", clip.path, "-t", f"{d:.3f}",
                          "-vn", "-ac", "2", "-ar", str(sfx.SR), "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2) if len(raw) >= 8 else np.zeros((0, 2), np.float32)
    out = np.zeros((n, 2), np.float32)
    out[: min(n, len(a))] = a[:n]
    rms = float(np.sqrt((out ** 2).mean()))
    if rms > 1e-4:
        out *= float(np.clip(10 ** (-19 / 20) / rms, 0.3, 6.0))
        out = np.tanh(out * 1.1) / 1.1   # soft limiter
    f = int(0.012 * sfx.SR)
    out[:f] *= np.linspace(0, 1, f)[:, None]
    out[-f:] *= np.linspace(1, 0, f)[:, None]
    return out


# ---------------------------------------------------------------- main
def render(topic, clips, out_path, palette=None):
    """clips: ordered list (reveal order, #1 last) with .start .dur .label .emoji .rank"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    palette = palette or random.choice(PALETTES)
    n = len(clips)
    title_arr = title_bar(topic, palette)
    canvas = np.zeros((H, W, 3), np.uint8)
    canvas[:TITLE_BAR_H] = title_arr

    from .sources import probe
    # the #1 clip gets a short extra tail, only if the source still has footage for it
    durs = [c.dur + (max(min(0.7, probe(c.path)[0] - c.start - c.dur), 0) if i == n - 1 else 0)
            for i, c in enumerate(clips)]
    frames_per = [max(int(round(d * FPS)), 1) for d in durs]
    total = sum(frames_per) / FPS
    tl = sfx.Timeline(total + 1.5)

    video_tmp = out_path.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video_tmp)], stdin=subprocess.PIPE)
    shown, t_cursor, silent = {}, 0.0, []
    fsize = W * VIDEO_H * 3
    for ci, c in enumerate(clips):
        nf, last = frames_per[ci], ci == n - 1
        base = list_layer(n, shown, c.rank)
        full_entry = entry_img(c.rank, c.label, c.emoji, dim=False)
        pop_steps = []
        for k in range(9):
            e = _ease_out_back(k / 8)
            pop_steps.append(_scaled(full_entry, 0.55 + 0.45 * e, min(1.0, (k + 1) / 4)))
        lab = label_img(c.label, c.emoji)
        lab_steps = [_scaled(lab, 0.5 + 0.5 * _ease_out_back(k / 7) * (1.15 if last else 1.0)) for k in range(8)]
        slot_cy = LIST_Y + (c.rank - 1) * STEP + STEP // 2

        dec = _decoder(c, durs[ci])
        prev = None
        for f in range(nf):
            buf = dec.stdout.read(fsize)
            while len(buf) < fsize:
                more = dec.stdout.read(fsize - len(buf))
                if not more:
                    break
                buf += more
            if len(buf) == fsize:
                prev = np.frombuffer(buf, np.uint8).reshape(VIDEO_H, W, 3)
            if prev is None:
                prev = np.zeros((VIDEO_H, W, 3), np.uint8)
            frame = prev
            if f < 7:  # punch-in zoom on every cut
                s = 1.0 + 0.13 * (1 - f / 7) ** 2
                im = Image.fromarray(frame).resize((int(W * s), int(VIDEO_H * s)), Image.BILINEAR)
                ox, oy = (im.width - W) // 2, (im.height - VIDEO_H) // 2
                frame = np.asarray(im.crop((ox, oy, ox + W, oy + VIDEO_H)))
            if f < 2:  # 2-frame flash
                frame = (frame * (1 - 0.3 / (f + 1)) + 255 * 0.3 / (f + 1)).astype(np.uint8)
            canvas[TITLE_BAR_H:] = frame
            img = Image.fromarray(canvas)
            img.paste(base, (LX, LIST_Y), base)
            if f < 9:
                p = pop_steps[f]
                img.paste(p, (LX, slot_cy - p.height // 2), p)
            else:
                img.paste(full_entry, (LX, slot_cy - ENTRY_H // 2), full_entry)
            t = f / FPS
            if 0.04 <= t < 1.35 + (0.4 if last else 0):
                k = min(int((t - 0.04) * FPS), 7)
                l_img = lab_steps[k]
                tail = 1.35 + (0.4 if last else 0)
                if t > tail - 0.2:
                    l_img = _scaled(l_img, 1.0, max(0.0, (tail - t) / 0.2))
                img.paste(l_img, ((W - l_img.width) // 2, 1430 - l_img.height // 2), l_img)
            enc.stdin.write(img.tobytes())
        dec.stdout.close()
        dec.wait()

        # ---- sound design for this cut
        T = t_cursor
        audio = _clip_audio(c, durs[ci])
        tl.mix_audio(audio, T)
        if np.abs(audio).max() < 0.02:
            silent.append((T, T + nf / FPS))
        tl.add("whoosh", max(T - 0.10, 0), 0.7)
        tl.add("pop", T + 0.05, 0.6)
        if last:
            tl.add("riser", max(T - 0.85, 0), 0.55)
            tl.add("impact", T, 0.95)
            tl.add("ding", T + 0.10, 0.8)
        else:
            tl.add("impact", T, 0.3)
        shown[c.rank] = (c.label, c.emoji)
        t_cursor += nf / FPS
        print(f"[render] clip {ci+1}/{n} rank #{c.rank} '{c.label}' done")
    enc.stdin.close()
    enc.wait()

    # ---- background music layer
    # only under clips with no sound of their own, so it never fights a clip's music
    bg_vol = float(os.getenv("BG_MUSIC_VOL", "0.18"))
    if bg_vol > 0 and silent:
        import random as _random
        bg = sfx.make_bg_music(total + 1.5, seed=_random.randint(0, 999))
        n_frames = min(len(bg), len(tl.buf))
        for a, b in silent:
            i, j = int(a * sfx.SR), min(int(b * sfx.SR), n_frames)
            tl.buf[i:j] += bg[i:j] * bg_vol
        print(f"[render] background music mixed in (vol={bg_vol})")

    # ---- audio mux + loudness normalisation (reference shorts sit around -9..-13 LUFS)
    import scipy.io.wavfile as wf
    wav = video_tmp.with_suffix(".wav")
    buf = tl.buf[: int(total * sfx.SR)]
    buf = np.tanh(buf * 0.9)
    wf.write(str(wav), sfx.SR, buf.astype(np.float32))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video_tmp), "-i", str(wav), "-c:v", "copy",
                    "-af", f"loudnorm=I={config.TARGET_LUFS}:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "44100", "-shortest", "-movflags", "+faststart", str(out_path)], check=True)
    video_tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    return out_path
