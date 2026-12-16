"""The 'director': labels, emojis, scores, ranking order, SEO text. Gemini if available, offline fallback otherwise."""
import base64, random, re, subprocess
from pathlib import Path
from . import config, gemini, topics

FALLBACK = [("Oh no", "😱"), ("RIP Bro", "😭"), ("Wrong move", "🤦"), ("Kaboom", "💥"), ("So bad", "💀"),
            ("Nope", "🙅"), ("Genius", "🧠"), ("Not again", "😩"), ("Pure chaos", "🌪️"), ("Why tho", "🤨"),
            ("Respect", "🫡"), ("Plot twist", "😳"), ("Brutal", "🥶"), ("Legend", "🐐")]
CHANNEL_BLURB = ("Welcome to LauraShorts! The craziest fails, unreal wins and brain-melting moments get ranked and "
                 "delivered straight into your doom-scrolling session. Subscribe for more rankings.")


def _frame(clip, out):
    mid = clip.start + clip.dur / 2
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.2f}", "-i", clip.path, "-frames:v", "1",
                    "-vf", "scale=360:-2", str(out)], check=False)
    return Path(out).read_bytes() if Path(out).exists() else None


def _first_emoji(s, default="😂"):
    m = re.search(r"[\U0001F300-\U0001FAFF☀-➿]️?", s or "")
    return m.group(0) if m else default


def _clean_label(s):
    s = re.sub(r"[\U0001F300-\U0001FAFF☀-➿️]", "", s or "").strip(" .!-")
    return " ".join(s.split()[:3])[:20] or "Wow"


def direct(topic, clips):
    n = len(clips)
    title = topics.title_text(topic)
    imgs = [_frame(c, config.WORK / f"frame{i}.jpg") for i, c in enumerate(clips)]
    meta = None
    if all(imgs):
        prompt = f"""You are the editor of a viral Shorts channel. Video: "{title}". There are {n} clips (images in order, source titles below).
For EACH clip give: "label" = 1-3 word punchy reaction/caption in casual slang (e.g. "RIP Bro", "Kaboom", "Wrong image", "Oh no", "last one standing"),
"emoji" = ONE fitting emoji, "score" = 1-10 how funny/impressive this clip is relative to the others (use the whole range, avoid ties).
Also write "description" (2 short lines, includes a question asking viewers to comment their own ranking) and "tags" (10 short lowercase tags).
Source titles: {[c.title[:80] for c in clips]}
Return JSON: {{"clips":[{{"label":"","emoji":"","score":0}}],"description":"","tags":[]}}"""
        meta = gemini.generate_json(prompt, images=imgs, temperature=0.9)
    ok = isinstance(meta, dict) and isinstance(meta.get("clips"), list) and len(meta["clips"]) == n
    fb = random.sample(FALLBACK, n)
    scores = random.sample(range(1, 11), n) if n <= 10 else [random.random() * 10 for _ in range(n)]
    seen = set()
    for i, c in enumerate(clips):
        if ok:
            m = meta["clips"][i]
            c.label, c.emoji = _clean_label(m.get("label")), _first_emoji(m.get("emoji"))
            c.score = float(m.get("score", 5)) + random.random() * 0.01
        else:
            c.label, c.emoji = fb[i]
            c.score = scores[i]
        while c.label.lower() in seen:
            c.label += "!"
        seen.add(c.label.lower())
    # rank 1 = highest score
    for r, c in enumerate(sorted(clips, key=lambda c: -c.score), start=1):
        c.rank = r
    # reveal order: shuffle ranks 2..n, #1 always last (the payoff)
    rest = [c for c in clips if c.rank != 1]
    random.shuffle(rest)
    ordered = rest + [c for c in clips if c.rank == 1]
    desc = (meta.get("description") if ok else None) or f"{title} - which one is YOUR #1? Comment your ranking 👇"
    tags = (meta.get("tags") if ok else None) or ["shorts", "ranking", "fails", "funny", "viral"]
    tags = [re.sub(r"[^a-z0-9 ]", "", str(t).lower()).strip() for t in tags][:15]
    full_desc = f"{desc}\n\n{CHANNEL_BLURB}\n\n#shorts #ranking #" + topic["noun"].lower() + " #viral"
    yt_title = f"{title} #shorts"
    return ordered, dict(title=yt_title[:100], description=full_desc, tags=[t for t in tags if t])
