"""Clip sourcing. Order: yt-dlp YouTube search -> Pexels stock (if key) -> local folder.
Every source returns Clip objects pointing at downloaded files in work/clips."""
import os, random, shutil, subprocess, sys
from dataclasses import dataclass
from pathlib import Path
from . import config


@dataclass
class Clip:
    path: str
    source_id: str
    title: str
    start: float = 0.0
    dur: float = 3.4
    label: str = ""
    emoji: str = "😂"
    score: float = 5.0
    rank: int = 0


def probe(path):
    """-> (duration, width, height, has_audio)"""
    import json
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                         capture_output=True, text=True).stdout
    j = json.loads(out)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = any(s["codec_type"] == "audio" for s in j["streams"])
    if not v:
        raise ValueError("no video stream")
    return float(j["format"]["duration"]), int(v["width"]), int(v["height"]), a


# ---------------------------------------------------------------- YouTube
def _ydl_opts(extra=None):
    o = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30, "retries": 3}
    if config.COOKIES_FILE and Path(config.COOKIES_FILE).exists():
        o["cookiefile"] = config.COOKIES_FILE
    if shutil.which("node"):
        o["js_runtimes"] = {"node": {}}  # yt-dlp needs a JS runtime for YouTube
    o.update(extra or {})
    return o


def from_youtube(queries, need, used, outdir):
    """
    Search + download YouTube clips in an isolated subprocess.
    This prevents yt-dlp sys.exit() / crashes (e.g. bot-detection, extractor errors)
    from killing the main process, same as the TikTok path.
    """
    import json, tempfile, os as _os

    outdir = Path(outdir)
    params = {
        "queries": list(queries),
        "need": need,
        "used": list(used),
        "outdir": str(outdir),
        "cookies": config.COOKIES_FILE if (config.COOKIES_FILE and Path(config.COOKIES_FILE).exists()) else "",
        "has_node": bool(shutil.which("node")),
        "proxy": config.YTDLP_PROXY,
    }

    worker_code = r'''
import sys, json, random
from pathlib import Path
import yt_dlp

params = json.loads(sys.stdin.read())
queries = params["queries"]
need    = params["need"]
used    = set(params["used"])
outdir  = Path(params["outdir"])
cookies = params["cookies"]
has_node = params["has_node"]

def _opts(extra=None):
    o = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30, "retries": 3}
    if cookies:
        o["cookiefile"] = cookies
    if has_node:
        o["js_runtimes"] = {"node": {}}
    if params["proxy"]:
        o["proxy"] = params["proxy"]
    o.update(extra or {})
    return o

found, seen = [], set()
with yt_dlp.YoutubeDL(_opts({"extract_flat": True})) as y:
    for q in queries:
        for suffix in (" #shorts", ""):
            try:
                res = y.extract_info(f"ytsearch25:{q}{suffix}", download=False)
            except Exception as e:
                print(f"[yt] search failed '{q}': {str(e)[:120]}", flush=True)
                continue
            for e in (res.get("entries") or []) if res else []:
                vid, dur = e.get("id"), e.get("duration") or 0
                if vid and vid not in seen and vid not in used and 5 <= dur <= 120:
                    seen.add(vid)
                    found.append({"id": vid, "title": (e.get("title") or "")[:120], "dur": dur})

random.shuffle(found)
print(f"[yt] {len(found)} short candidates", flush=True)

clips, blocked = [], 0
opts = _opts({
    # Prefer combined MP4 first (works for most Shorts), then video+audio merge, then any single best.
    "format": (
        "best[ext=mp4][height<=1080]/"
        "bv*[height<=1080][ext=mp4]+ba/bv*[height<=1080]+ba/"
        "b[height<=1080]/best"
    ),
    "merge_output_format": "mp4",
    "outtmpl": str(outdir / "%(id)s.%(ext)s"),
})
with yt_dlp.YoutubeDL(opts) as y:
    for e in found:
        if len(clips) >= need:
            break
        if blocked >= 3:
            print("[yt] bot check 3 times in a row - this IP is blocked, giving up", flush=True)
            break
        try:
            info = y.extract_info(f"https://www.youtube.com/watch?v={e['id']}", download=True)
            p = y.prepare_filename(info)
            if not Path(p).exists():
                p = str(Path(p).with_suffix(".mp4"))
            if not Path(p).exists():
                continue
            blocked = 0
            clips.append({"path": p, "source_id": e["id"], "title": e.get("title") or ""})
            print(f"[yt] got {e['id']} ({info.get('duration') or 0:.0f}s)", flush=True)
        except Exception as ex:
            blocked = blocked + 1 if "not a bot" in str(ex) else 0
            print(f"[yt] download failed {e['id']}: {str(ex)[:120]}", flush=True)

sys.stdout.write(json.dumps(clips))
'''

    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(worker_code)
        worker_path = tf.name

    result_clips = []
    try:
        result = subprocess.run(
            [sys.executable, worker_path],
            input=json.dumps(params).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=None,   # let worker log lines show in console
            timeout=300,
        )
        if result.stdout:
            raw = result.stdout.decode("utf-8", errors="replace").strip()
            clip_data = None
            # JSON array is written last; parse from the last '[' that yields a valid array.
            pos = len(raw)
            while True:
                pos = raw.rfind("[", 0, pos)
                if pos == -1:
                    break
                try:
                    candidate = json.loads(raw[pos:])
                    if isinstance(candidate, list):
                        clip_data = candidate
                        break
                except Exception:
                    pass
                pos -= 1
            if clip_data:
                for d in clip_data:
                    result_clips.append(Clip(
                        path=d["path"],
                        source_id=d["source_id"],
                        title=d.get("title") or "",
                    ))
    except subprocess.TimeoutExpired:
        print("[yt] worker process timed out (300s)")
    except Exception as ex:  # noqa: BLE001
        print(f"[yt] worker error: {str(ex)[:100]}")
    finally:
        try:
            _os.unlink(worker_path)
        except Exception:  # noqa: BLE001
            pass
    return result_clips


# ---------------------------------------------------------------- TikTok (yt-dlp + optional cookies)
# Seed creators indexed by topic keywords — used as fallback when no cookies available.
# Format: keyword fragment -> list of TikTok @handles known to post that content.
_TT_SEEDS = {
    "fail":     ["failsoftheweek", "fails.daily", "bestfailsoftheweek", "failstagram", "fails_daily2"],
    "cat":      ["catfails", "catsofttiktok", "dailycats0", "funnycatvideos1", "cat_vines"],
    "dog":      ["dogfails", "funnydog.videos", "dogsoftiktok_", "dogvines1", "dailydogs2"],
    "gym":      ["gymfailsofficial", "gymfails1", "gymmemes0"],
    "skate":    ["skatefails1", "skateboardfails", "sk8fails"],
    "bike":     ["bikefails1", "mtbfails"],
    "cook":     ["cookingfails1", "kitchenfails"],
    "wedding":  ["weddingfails1", "bridezilla.fails"],
    "prank":    ["prankfails1", "prank.fails"],
    "magic":    ["magicreactions", "streetmagic.shorts"],
    "trick":    ["trickshots1", "dailytrickshots"],
    "satisf":   ["satisfying_videos1", "satisfyingclips"],
    "animal":   ["animalfails1", "funnyanimalvines"],
    "sport":    ["sportsfails", "sportsfails2"],
    "water":    ["waterslide.fails", "poolfails1"],
    "snow":     ["snowfails1", "winterfails"],
    "dance":    ["dancefails", "dancefails1"],
    "football": ["footballfails", "soccerfails1"],
    "golf":     ["golffails1"],
    "fishing":  ["fishingfails", "fishingfails1"],
}

_TT_DEFAULT_SEEDS = ["failsoftheweek", "fails.daily", "bestfailsoftheweek"]


def _tt_creators_for(queries):
    """Pick relevant creator handles based on query keywords."""
    handles = []
    seen = set()
    for q in queries:
        q_lower = q.lower()
        for kw, creators in _TT_SEEDS.items():
            if kw in q_lower:
                for h in creators:
                    if h not in seen:
                        seen.add(h)
                        handles.append(h)
    if not handles:
        for h in _TT_DEFAULT_SEEDS:
            if h not in seen:
                handles.append(h)
    return handles


def _tiktok_search_urls(query, max_results=30):
    """
    Find TikTok video URLs for a keyword.
    Strategy 1: DuckDuckGo HTML (clean URLs, no JS needed)
    Strategy 2: Bing (parses href links)
    Returns a list of URL strings. No API key required.
    """
    import re, urllib.parse, json, tempfile, os
    urls = []
    seen = set()
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    # TikTok video URL pattern
    tt_re = re.compile(r'https?://(?:www\.)?tiktok\.com/@[\w.]+/video/(\d{15,20})')

    def _add(u):
        u = u.split("?")[0].split("\\")[0]
        u = urllib.parse.unquote(u).rstrip("/")
        if tt_re.search(u) and u not in seen:
            seen.add(u)
            urls.append(u)

    def _extract(html):
        # direct matches
        for m in tt_re.finditer(html):
            _add(m.group(0))
        # URL-encoded variants
        for m in tt_re.finditer(urllib.parse.unquote(html)):
            _add(m.group(0))
        # /url?q= Google-style redirect links
        for m in re.finditer(r'/url\?q=(https?://(?:www\.)?tiktok\.com/@[\w.]+/video/\d+)', html):
            _add(urllib.parse.unquote(m.group(1)))

    for search_url in [
        f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus('site:tiktok.com ' + query)}",
        f"https://www.bing.com/search?q={urllib.parse.quote_plus('site:tiktok.com ' + query)}&count=20",
    ]:
        if len(urls) >= max_results:
            break
        r = _subprocess_get(search_url, headers=headers, timeout=20)
        if r and r[0] == 200:
            _extract(r[1])

    return list(dict.fromkeys(urls))[:max_results]


def _subprocess_get(url, headers=None, timeout=20):
    """
    HTTP GET in a subprocess to avoid urllib3 segfaults on Windows/Python 3.12.
    Returns (status_code, body_text) or None on failure.
    """
    import json, tempfile, os as _os
    header_json = json.dumps(headers or {})
    code = f"""
import sys, json, urllib.request, socket
socket.setdefaulttimeout({timeout})
url = {url!r}
headers = json.loads({header_json!r})
req = urllib.request.Request(url, headers=headers)
try:
    with urllib.request.urlopen(req, timeout={timeout}) as r:
        body = r.read().decode('utf-8', errors='replace')
    sys.stdout.buffer.write(json.dumps([r.status, body]).encode('utf-8'))
    sys.exit(0)
except Exception as e:
    sys.exit(1)
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(code)
        tf_path = tf.name
    try:
        result = subprocess.run(
            [sys.executable, tf_path],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=timeout + 5
        )
        if result.returncode == 0 and result.stdout:
            parsed = json.loads(result.stdout.decode("utf-8", errors="replace"))
            return parsed[0], parsed[1]
        return None
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            _os.unlink(tf_path)
        except Exception:  # noqa: BLE001
            pass


def from_tiktok(queries, need, used, outdir):
    """
    Download TikTok clips with audio via yt-dlp.
    Runs entirely in an isolated subprocess to avoid yt-dlp/urllib3 segfaults
    on Windows Python 3.12. Results are passed back via a JSON file.
    """
    import json, tempfile, os as _os

    tt_cookies = config.TIKTOK_COOKIES_FILE
    outdir = Path(outdir)

    # Serialise all inputs as JSON for the subprocess script
    params = {
        "queries": list(queries),
        "need": need,
        "used": list(used),
        "outdir": str(outdir),
        "tt_cookies": tt_cookies,
        "proxy": config.YTDLP_PROXY,
        "seeds": _TT_SEEDS,
        "default_seeds": _TT_DEFAULT_SEEDS,
    }

    # The subprocess script: does all yt-dlp work and writes clip info to a result JSON
    worker_code = r'''
import sys, json, os, random, subprocess, re, urllib.parse, urllib.request, socket
from pathlib import Path

params = json.loads(sys.stdin.read())
queries   = params["queries"]
need      = params["need"]
used      = set(params["used"])
outdir    = Path(params["outdir"])
tt_cookies = params["tt_cookies"]
TT_SEEDS  = params["seeds"]
TT_DEFAULT_SEEDS = params["default_seeds"]

def _tt_creators_for(queries):
    handles, seen = [], set()
    for q in queries:
        q_lower = q.lower()
        for kw, creators in TT_SEEDS.items():
            if kw in q_lower:
                for h in creators:
                    if h not in seen:
                        seen.add(h); handles.append(h)
    if not handles:
        for h in TT_DEFAULT_SEEDS:
            if h not in seen:
                handles.append(h)
    return handles

def _search_urls(query, max_results=25):
    urls, seen = [], set()
    tt_re = re.compile(r"https?://(?:www\.)?tiktok\.com/@[\w.]+/video/(\d{15,20})")
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    def _add(u):
        u = urllib.parse.unquote(u.split("?")[0].rstrip("/"))
        if tt_re.search(u) and u not in seen:
            seen.add(u); urls.append(u)
    def _fetch(url):
        try:
            socket.setdefaulttimeout(15)
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception:
            return ""
    for search_base in [
        "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote_plus(f"site:tiktok.com {query}"),
        "https://www.bing.com/search?q=" + urllib.parse.quote_plus(f"site:tiktok.com {query}") + "&count=20",
    ]:
        html = _fetch(search_base)
        for m in tt_re.finditer(html): _add(m.group(0))
        for m in tt_re.finditer(urllib.parse.unquote(html)): _add(m.group(0))
        for m in re.finditer(r"/url\?q=(https?://(?:www\.)?tiktok\.com/@[\w.]+/video/\d+)", html):
            _add(urllib.parse.unquote(m.group(1)))
        if len(urls) >= max_results: break
    return list(dict.fromkeys(urls))[:max_results]

import yt_dlp

all_urls, seen_urls = [], set()

# Phase 1: web search
for q in queries:
    for url in _search_urls(q):
        if url not in seen_urls:
            seen_urls.add(url); all_urls.append(url)

# Phase 2: creator pages
if len(all_urls) < need * 2:
    creators = _tt_creators_for(queries)
    print(f"[tiktok] web search: {len(all_urls)} URLs, trying {len(creators)} creator pages", flush=True)
    flat_opts = {
        "quiet": True, "no_warnings": True, "extract_flat": True,
        "playlistend": max(need * 3, 15), "socket_timeout": 20, "retries": 1,
    }
    if tt_cookies and Path(tt_cookies).exists():
        flat_opts["cookiefile"] = tt_cookies
    with yt_dlp.YoutubeDL(flat_opts) as y:
        for handle in creators:
            if len(all_urls) >= need * 4: break
            try:
                res = y.extract_info(f"https://www.tiktok.com/@{handle}", download=False)
                for e in (res.get("entries") or []) if res else []:
                    dur = e.get("duration") or 0
                    vid_url = e.get("url") or f"https://www.tiktok.com/@{handle}/video/{e.get('id','')}"
                    if 4 <= dur <= 90 and vid_url not in seen_urls:
                        seen_urls.add(vid_url); all_urls.append(vid_url)
                if any(e.get("entries") for e in [] if False): pass
            except Exception as ex:
                print(f"[tiktok] @{handle}: {str(ex)[:60]}", flush=True)

# Phase 3: hashtag (needs cookies)
if len(all_urls) < need and tt_cookies and Path(tt_cookies).exists():
    flat_opts2 = {"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": 20, "cookiefile": tt_cookies}
    with yt_dlp.YoutubeDL(flat_opts2) as y:
        for q in queries:
            tag = q.replace(" ", "").lower()
            try:
                res = y.extract_info(f"https://www.tiktok.com/tag/{tag}", download=False)
                for e in (res.get("entries") or []) if res else []:
                    u = e.get("url") or ""
                    if u and u not in seen_urls:
                        seen_urls.add(u); all_urls.append(u)
            except Exception: pass

if not all_urls:
    print("[tiktok] no candidate URLs", flush=True)
    sys.stdout.write(json.dumps([]))
    sys.exit(0)

random.shuffle(all_urls)
print(f"[tiktok] {len(all_urls)} candidate URLs", flush=True)

ydl_opts = {
    "quiet": True, "no_warnings": True, "noplaylist": True,
    "socket_timeout": 30, "retries": 2,
    "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best",
    "merge_output_format": "mp4",
    "outtmpl": str(outdir / "tt_%(id)s.%(ext)s"),
}
if tt_cookies and Path(tt_cookies).exists():
    ydl_opts["cookiefile"] = tt_cookies
if params["proxy"]:
    ydl_opts["proxy"] = params["proxy"]

clips = []
with yt_dlp.YoutubeDL(ydl_opts) as y:
    for url in all_urls:
        if len(clips) >= need: break
        vid_id = url.rstrip("/").split("/")[-1]
        sid = f"tt{vid_id}"
        if sid in used or any(c["source_id"] == sid for c in clips):
            continue
        try:
            info = y.extract_info(url, download=True)
            if not info: continue
            dur = info.get("duration") or 0
            if not (4 <= dur <= 90): continue
            p = y.prepare_filename(info)
            if not Path(p).exists():
                p = str(Path(p).with_suffix(".mp4"))
            if not Path(p).exists():
                matches = list(outdir.glob(f"tt_{vid_id}.*"))
                p = str(matches[0]) if matches else None
            if not p or not Path(p).exists(): continue
            clips.append({"path": p, "source_id": sid, "title": (info.get("title") or "")[:120]})
            print(f"[tiktok] got {sid} ({dur:.0f}s)", flush=True)
        except Exception as ex:
            print(f"[tiktok] failed {url}: {str(ex)[:80]}", flush=True)

sys.stdout.write(json.dumps(clips))
'''

    # Write worker to a temp file and run it
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(worker_code)
        worker_path = tf.name

    result_clips = []
    try:
        result = subprocess.run(
            [sys.executable, worker_path],
            input=json.dumps(params).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=None,   # let stderr print directly to console
            timeout=300,
        )
        if result.stdout:
            raw = result.stdout.decode("utf-8", errors="replace").strip()
            # find the last JSON array in stdout (worker prints log lines then JSON)
            clip_data = None
            pos = len(raw)
            while True:
                pos = raw.rfind("[", 0, pos)
                if pos == -1:
                    break
                try:
                    candidate = json.loads(raw[pos:])
                    if isinstance(candidate, list):
                        clip_data = candidate
                        break
                except Exception:
                    pass
                pos -= 1
            if clip_data:
                for d in clip_data:
                    result_clips.append(Clip(
                        path=d["path"],
                        source_id=d["source_id"],
                        title=d["title"],
                    ))
    except subprocess.TimeoutExpired:
        print("[tiktok] worker process timed out (300s)")
    except Exception as ex:  # noqa: BLE001
        print(f"[tiktok] worker error: {str(ex)[:100]}")
    finally:
        try:
            _os.unlink(worker_path)
        except Exception:  # noqa: BLE001
            pass
    return result_clips

    # --- Phase 1: gather candidate URLs via web search ---
    all_urls = []
    seen_urls = set()

    for q in queries:
        for url in _tiktok_search_urls(q, max_results=20):
            if url not in seen_urls:
                seen_urls.add(url)
                all_urls.append(url)

    # --- Phase 2: creator-page fallback if search yielded nothing ---
    if len(all_urls) < need * 2:
        creators = _tt_creators_for(queries)
        print(f"[tiktok] web search found {len(all_urls)} URLs, trying {len(creators)} creator pages", flush=True)
        # Run creator-page extraction in a subprocess so yt-dlp sys.exit() can't kill us
        import json, tempfile, os as _os
        for handle in creators:
            if len(all_urls) >= need * 4:
                break
            code = f"""
import sys, json
sys.path.insert(0, '.')
import yt_dlp
flat_opts = {{
    "quiet": True, "no_warnings": True, "extract_flat": True,
    "playlistend": 15, "socket_timeout": 20, "retries": 1,
}}
tt_cookies = {tt_cookies!r}
from pathlib import Path
if tt_cookies and Path(tt_cookies).exists():
    flat_opts["cookiefile"] = tt_cookies
results = []
with yt_dlp.YoutubeDL(flat_opts) as y:
    try:
        res = y.extract_info("https://www.tiktok.com/@{handle}", download=False)
        for e in (res.get("entries") or []) if res else []:
            dur = e.get("duration") or 0
            vid_url = e.get("url") or f"https://www.tiktok.com/@{handle}/video/{{e.get('id','')}}"
            if 4 <= dur <= 90:
                results.append(vid_url)
    except Exception:
        pass
sys.stdout.buffer.write(json.dumps(results).encode("utf-8"))
"""
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
                tf.write(code)
                tf_path = tf.name
            try:
                result = subprocess.run(
                    [sys.executable, tf_path],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=45
                )
                if result.returncode == 0 and result.stdout:
                    page_urls = json.loads(result.stdout.decode("utf-8", errors="replace"))
                    for u in page_urls:
                        if u not in seen_urls:
                            seen_urls.add(u)
                            all_urls.append(u)
                    if page_urls:
                        print(f"[tiktok] @{handle}: {len(page_urls)} videos", flush=True)
            except subprocess.TimeoutExpired:
                print(f"[tiktok] @{handle} timed out")
            except Exception as ex:  # noqa: BLE001
                print(f"[tiktok] @{handle} subprocess error: {str(ex)[:60]}")
            finally:
                try:
                    _os.unlink(tf_path)
                except Exception:  # noqa: BLE001
                    pass

    # --- Phase 3: hashtag pages (needs cookies) ---
    if len(all_urls) < need and tt_cookies and Path(tt_cookies).exists():
        import json, tempfile, os as _os
        for q in queries:
            tag = q.replace(" ", "").lower()
            code = f"""
import sys, json
sys.path.insert(0, '.')
import yt_dlp
flat_opts = {{
    "quiet": True, "no_warnings": True, "extract_flat": True,
    "playlistend": 20, "cookiefile": {tt_cookies!r},
}}
results = []
with yt_dlp.YoutubeDL(flat_opts) as y:
    try:
        res = y.extract_info("https://www.tiktok.com/tag/{tag}", download=False)
        for e in (res.get("entries") or []) if res else []:
            dur = e.get("duration") or 0
            vid_url = e.get("url") or ""
            if vid_url and 4 <= dur <= 90:
                results.append(vid_url)
    except Exception:
        pass
sys.stdout.buffer.write(json.dumps(results).encode("utf-8"))
"""
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
                tf.write(code)
                tf_path = tf.name
            try:
                result = subprocess.run(
                    [sys.executable, tf_path],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=45
                )
                if result.returncode == 0 and result.stdout:
                    page_urls = json.loads(result.stdout.decode("utf-8", errors="replace"))
                    for u in page_urls:
                        if u not in seen_urls:
                            seen_urls.add(u)
                            all_urls.append(u)
            except Exception:  # noqa: BLE001
                pass
            finally:
                try:
                    _os.unlink(tf_path)
                except Exception:  # noqa: BLE001
                    pass

    if not all_urls:
        print("[tiktok] no candidate URLs found")
        return []

    random.shuffle(all_urls)
    print(f"[tiktok] {len(all_urls)} candidate URLs to try", flush=True)

    # --- Download (each in isolated subprocess so yt-dlp sys.exit can't kill us) ---
    import json, tempfile, os as _os
    clips = []
    for url in all_urls:
        if len(clips) >= need:
            break
        vid_id = url.rstrip("/").split("/")[-1]
        sid = f"tt{vid_id}"
        if sid in used or any(c.source_id == sid for c in clips):
            continue
        dest = outdir / f"tt_{vid_id}.mp4"
        code = f"""
import sys, json
sys.path.insert(0, '.')
import yt_dlp
from pathlib import Path
url = {url!r}
dest = {str(dest)!r}
tt_cookies = {tt_cookies!r}
ydl_opts = {{
    "quiet": True, "no_warnings": True, "noplaylist": True,
    "socket_timeout": 30, "retries": 2,
    "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best",
    "merge_output_format": "mp4",
    "outtmpl": dest,
}}
if tt_cookies and Path(tt_cookies).exists():
    ydl_opts["cookiefile"] = tt_cookies
result = {{"ok": False, "dur": 0, "title": "", "path": dest}}
with yt_dlp.YoutubeDL(ydl_opts) as y:
    try:
        info = y.extract_info(url, download=True)
        if info:
            dur = info.get("duration") or 0
            p = y.prepare_filename(info)
            if not Path(p).exists():
                p = str(Path(p).with_suffix(".mp4"))
            if Path(p).exists() and 4 <= dur <= 90:
                result = {{"ok": True, "dur": dur, "title": (info.get("title") or "")[:120], "path": p}}
    except Exception as e:
        pass
sys.stdout.buffer.write(json.dumps(result).encode("utf-8"))
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
            tf.write(code)
            tf_path = tf.name
        try:
            result = subprocess.run(
                [sys.executable, tf_path],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=90
            )
            if result.returncode == 0 and result.stdout:
                info = json.loads(result.stdout.decode("utf-8", errors="replace"))
                if info.get("ok") and Path(info["path"]).exists():
                    clips.append(Clip(
                        path=info["path"],
                        source_id=sid,
                        title=info["title"],
                    ))
                    print(f"[tiktok] got {sid} ({info['dur']:.0f}s) {info['title'][:40]}", flush=True)
        except subprocess.TimeoutExpired:
            print(f"[tiktok] download timeout: {url}")
            dest.unlink(missing_ok=True)
        except Exception as ex:  # noqa: BLE001
            print(f"[tiktok] download error {url}: {str(ex)[:80]}")
        finally:
            try:
                _os.unlink(tf_path)
            except Exception:  # noqa: BLE001
                pass
    return clips



def _download(url, dest, headers=None, max_mb=150):
    # Spawn a subprocess for each download to avoid urllib3/SSL segfaults on Windows (Python 3.12)
    import sys, json, tempfile, os
    dest = Path(dest)
    header_json = json.dumps(headers or {})
    code = f"""
import sys, json, urllib.request, pathlib, socket
url = {url!r}
dest = {str(dest)!r}
max_mb = {max_mb}
headers = json.loads({header_json!r})
req = urllib.request.Request(url, headers={{"User-Agent": "Mozilla/5.0", **headers}})
size = 0
socket.setdefaulttimeout(30)
try:
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
        while True:
            c = r.read(1 << 20)
            if not c:
                break
            size += len(c)
            if size > max_mb << 20:
                raise ValueError("too big")
            f.write(c)
    sys.exit(0 if size > 0 else 1)
except Exception as e:
    pathlib.Path(dest).unlink(missing_ok=True)
    print(str(e), file=sys.stderr)
    sys.exit(1)
"""
    # Write code to temp file to avoid shell quoting issues
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as tf:
        tf.write(code)
        tf_path = tf.name
    try:
        result = subprocess.run(
            [sys.executable, tf_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=45
        )
        if result.returncode == 0 and dest.exists() and dest.stat().st_size > 0:
            return True
        err = result.stderr.decode(errors="replace").strip()
        if err:
            print(f"[dl] failed {url[:70]}...: {err[:100]}")
        dest.unlink(missing_ok=True)
        return False
    except subprocess.TimeoutExpired:
        print(f"[dl] timeout {url[:70]}...")
        dest.unlink(missing_ok=True)
        return False
    except Exception as e:  # noqa: BLE001
        print(f"[dl] failed {url[:70]}...: {str(e)[:100]}")
        dest.unlink(missing_ok=True)
        return False
    finally:
        try:
            os.unlink(tf_path)
        except Exception:  # noqa: BLE001
            pass


def _get_json(url, **kw):
    import requests
    try:
        r = requests.get(url, timeout=30, **kw)
        r.raise_for_status()
        return r.json()
    except Exception as e:  # noqa: BLE001
        print(f"[api] {url.split('?')[0]} failed: {str(e)[:100]}")
        return {}


# ---------------------------------------------------------------- Pexels (free key)
def from_pexels(queries, need, used, outdir):
    if not config.PEXELS_KEY:
        return []
    clips = []
    for q in queries:
        j = _get_json("https://api.pexels.com/videos/search", headers={"Authorization": config.PEXELS_KEY},
                      params={"query": q, "orientation": "portrait", "per_page": 20})
        for v in j.get("videos", []):
            sid = f"pexels{v['id']}"
            if sid in used or any(c.source_id == sid for c in clips) or v.get("duration", 0) < 5:
                continue
            files = [f for f in v["video_files"] if f.get("file_type") == "video/mp4" and (f.get("width") or 0) >= 720]
            if not files:
                continue
            f = min(files, key=lambda f: abs((f.get("height") or 0) - 1920))
            dest = outdir / f"{sid}.mp4"
            if _download(f["link"], dest):
                clips.append(Clip(path=str(dest), source_id=sid, title=q))
            if len(clips) >= need:
                return clips
    return clips


# ---------------------------------------------------------------- Pixabay (free key)
def from_pixabay(queries, need, used, outdir):
    if not config.PIXABAY_KEY:
        return []
    clips = []
    for q in queries:
        j = _get_json("https://pixabay.com/api/videos/",
                      params={"key": config.PIXABAY_KEY, "q": q[:100], "per_page": 20, "safesearch": "true"})
        for h in j.get("hits", []):
            sid = f"pixabay{h['id']}"
            if sid in used or any(c.source_id == sid for c in clips) or h.get("duration", 0) < 5:
                continue
            vids = h.get("videos") or {}
            pick = next((vids[k] for k in ("medium", "small", "large", "tiny")
                         if vids.get(k, {}).get("url") and (vids[k].get("width") or 0) >= 720), None)
            if not pick:
                continue
            dest = outdir / f"{sid}.mp4"
            if _download(pick["url"], dest):
                clips.append(Clip(path=str(dest), source_id=sid, title=q))
            if len(clips) >= need:
                return clips
    return clips


# ---------------------------------------------------------------- Coverr (free key)
def from_coverr(queries, need, used, outdir):
    if not config.COVERR_KEY:
        return []
    clips = []
    for q in queries:
        for vertical in (True, False):
            params = {"query": q, "page_size": 20, "urls": "true", "api_key": config.COVERR_KEY}
            if vertical:
                params["filter"] = "is_vertical:true"
            j = _get_json("https://api.coverr.co/videos", headers={"Authorization": f"Bearer {config.COVERR_KEY}"},
                          params=params)
            for h in j.get("hits", []):
                sid = f"coverr{h['id']}"
                u = h.get("urls") or {}
                url = u.get("mp4_download") or u.get("mp4")
                if sid in used or any(c.source_id == sid for c in clips) or not url or h.get("duration", 0) < 5 or any(c.source_id == sid for c in clips):
                    continue
                dest = outdir / f"{sid}.mp4"
                if _download(url, dest, headers={"Authorization": f"Bearer {config.COVERR_KEY}"}):
                    clips.append(Clip(path=str(dest), source_id=sid, title=q))
                if len(clips) >= need:
                    return clips
    return clips


# ---------------------------------------------------------------- Giphy (free key) - lots of fail/reaction loops
def from_giphy(queries, need, used, outdir):
    if not config.GIPHY_KEY:
        return []
    clips = []
    for q in queries:
        j = _get_json("https://api.giphy.com/v1/gifs/search",
                      params={"api_key": config.GIPHY_KEY, "q": q, "limit": 25, "rating": "pg-13"})
        for g in j.get("data", []):
            sid = f"giphy{g['id']}"
            im = g.get("images", {})
            url = (im.get("original") or {}).get("mp4") or (im.get("hd") or {}).get("mp4")
            if sid in used or any(c.source_id == sid for c in clips) or not url:
                continue
            dest = outdir / f"{sid}.mp4"
            if not _download(url, dest, max_mb=40):
                continue
            try:
                if probe(dest)[0] < 2.0:      # too short to be a clip
                    dest.unlink(missing_ok=True)
                    continue
            except Exception:  # noqa: BLE001
                dest.unlink(missing_ok=True)
                continue
            clips.append(Clip(path=str(dest), source_id=sid, title=g.get("title") or q))
            if len(clips) >= need:
                return clips
    return clips


# ---------------------------------------------------------------- Internet Archive (NO key; CC/public-domain mostly)
_ARCHIVE_STOP = {
    "funniest", "funny", "best", "shorts", "short", "video", "videos", "viral",
    "craziest", "insane", "insanely", "most", "satisfying", "amazing", "wow",
    "moments", "items", "builds", "setups", "compilation",
}


def _search_terms(q):
    """Normalize a search phrase into meaningful terms for strict matching/stemming."""
    import re
    terms = []
    for w in re.findall(r"[a-z0-9]+", (q or "").lower()):
        if len(w) < 3 or w in _ARCHIVE_STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if w not in terms:
            terms.append(w)
    return terms


def _archive_field_query(q):
    """Require the main topic word in the title; full-text matches random descriptions."""
    terms = _search_terms(q)
    if not terms:
        return None
    if len(terms) == 1:
        return f"title:({terms[0]}) AND mediatype:(movies)"
    rest = " AND ".join(terms[1:])
    return f"title:({terms[0]}) AND (title:({rest}) OR subject:({rest})) AND mediatype:(movies)"


def _archive_text(doc, key):
    v = doc.get(key) or ""
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    return str(v)


def _archive_relevance(doc, terms):
    """Score title-heavy matches; reject items where the topic word only appears in tags."""
    title = _archive_text(doc, "title").lower()
    subject = _archive_text(doc, "subject").lower()
    if terms and terms[0] not in title:
        return 0
    score = 0
    for t in terms:
        if t in title:
            score += 3
        elif t in subject:
            score += 1
    return score


def from_archive(queries, need, used, outdir):
    from urllib.parse import quote

    # More specific queries first (e.g. "scooter fails" before "scooter").
    ordered = sorted(queries, key=lambda q: len(_search_terms(q)), reverse=True)
    candidates = {}

    # Collect and rank matches first, so all-title matches win over tag-only matches.
    for q in ordered:
        terms = _search_terms(q)
        aq = _archive_field_query(q)
        if not aq:
            continue
        j = _get_json("https://archive.org/advancedsearch.php",
                      params={"q": aq, "fl[]": ["identifier", "title", "subject"],
                              "rows": 20, "output": "json", "sort[]": "downloads desc"})
        for d in (j.get("response") or {}).get("docs", []):
            ident = d.get("identifier")
            if not ident:
                continue
            score = _archive_relevance(d, terms)
            if score < 4:  # main topic word must be in the title
                continue
            if ident not in candidates or score > candidates[ident][0]:
                candidates[ident] = (score, d)

    # Relaxed pass: if strict matches are short, allow topic-only title/subject matches.
    if len(candidates) < need:
        relaxed_seen = set()
        for q in ordered:
            terms = _search_terms(q)
            if not terms:
                continue
            main = terms[0]
            rq = f"(title:({main}) OR subject:({main})) AND mediatype:(movies)"
            j = _get_json("https://archive.org/advancedsearch.php",
                          params={"q": rq, "fl[]": ["identifier", "title", "subject"],
                                  "rows": 20, "output": "json", "sort[]": "downloads desc"})
            for d in (j.get("response") or {}).get("docs", []):
                ident = d.get("identifier")
                if not ident or ident in relaxed_seen or ident in candidates:
                    continue
                text = (_archive_text(d, "title") + " " + _archive_text(d, "subject")).lower()
                if main not in text:
                    continue
                relaxed_seen.add(ident)
                candidates[ident] = (3 if main in _archive_text(d, "title").lower() else 1, d)

    clips = []
    for score, d in sorted(candidates.values(), key=lambda x: -x[0]):
        ident = d["identifier"]
        sid = f"archive_{ident}"
        if sid in used or any(c.source_id == sid for c in clips):
            continue
        meta = _get_json(f"https://archive.org/metadata/{ident}")
        files = [f for f in meta.get("files", []) if f.get("name", "").lower().endswith(".mp4")
                 and 1_000_000 < int(f.get("size") or 0) < 80_000_000]
        if not files:
            continue
        f = max(files, key=lambda f: int(f["size"]))
        dest = outdir / f"{sid}.mp4"
        if not _download(f"https://archive.org/download/{ident}/{quote(f['name'])}", dest, max_mb=80):
            continue
        try:
            if not (5 <= probe(dest)[0] <= 900):
                dest.unlink(missing_ok=True)
                continue
        except Exception:  # noqa: BLE001
            dest.unlink(missing_ok=True)
            continue
        real_title = _archive_text(d, "title") or _archive_text(d, "subject") or ident
        clips.append(Clip(path=str(dest), source_id=sid, title=f"{real_title[:100]} ({ident}) [rel={score}]"))
        if len(clips) >= need:
            return clips
    return clips


# ---------------------------------------------------------------- local
def from_folder(folder, need, used):
    files = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"))
    return [Clip(path=str(p), source_id=p.stem, title=p.stem) for p in files if p.stem not in used][:need]


PROVIDERS = {"youtube": from_youtube, "tiktok": from_tiktok, "pexels": from_pexels, "pixabay": from_pixabay,
             "coverr": from_coverr, "giphy": from_giphy, "archive": from_archive}
FAIL_LIKE = ("youtube", "tiktok", "giphy", "archive")   # these understand 'funny fails' style queries; stock sites need plain words


def gather(topic, need, used, local_dir=None):
    outdir = config.WORK / "clips"
    outdir.mkdir(parents=True, exist_ok=True)
    if local_dir:
        return from_folder(local_dir, need, used)
    stock_q = [topic["topic"], f"{topic['topic']} {topic['noun']}"] + list(topic["queries"])
    clips = []
    for name in config.SOURCE_ORDER:
        fn = PROVIDERS.get(name)
        if not fn or len(clips) >= need:
            continue
        try:
            got = fn(topic["queries"] if name in FAIL_LIKE else stock_q, need - len(clips) + (6 if name == "archive" else 0),
                     used | {c.source_id for c in clips}, outdir)
        except Exception as e:  # noqa: BLE001 - one broken provider must never kill the run
            print(f"[sources] {name} crashed: {e}")
            got = []
        print(f"[sources] {name}: {len(got)} clip(s)")
        clips += got
    uniq = {}
    for c in clips:
        uniq.setdefault(c.source_id, c)
    return list(uniq.values())
