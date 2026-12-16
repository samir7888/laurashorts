"""Test YouTube search for short clips + download one."""
import sys, json, subprocess, tempfile, os, shutil
sys.path.insert(0, ".")
from aurashorts import config, sources
from pathlib import Path

outdir = config.WORK / "clips"
shutil.rmtree(config.WORK, ignore_errors=True)
outdir.mkdir(parents=True, exist_ok=True)

worker = r'''
import sys, json
import yt_dlp

queries = ["cat fails funny #shorts", "cat fails funny"]
opts = {
    "quiet": True, "no_warnings": True, "noplaylist": True,
    "socket_timeout": 30, "retries": 2, "extract_flat": True,
}
found = []
seen = set()
with yt_dlp.YoutubeDL(opts) as y:
    for q in queries:
        try:
            res = y.extract_info(f"ytsearch25:{q}", download=False)
            for e in (res.get("entries") or []):
                vid, dur = e.get("id"), e.get("duration") or 0
                if vid and vid not in seen and 5 <= dur <= 120:
                    seen.add(vid)
                    found.append({"id": vid, "title": e.get("title","")[:80], "dur": dur})
        except Exception as ex:
            print(f"[yt] search error: {str(ex)[:80]}", flush=True)

print(f"[yt] found {len(found)} short candidates", flush=True)
for f in found[:5]:
    print(f"  {f['id']} {f['dur']}s {f['title']}", flush=True)
sys.stdout.write(json.dumps(found))
'''

with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
    tf.write(worker)
    p = tf.name

print("Searching YouTube for shorts...", flush=True)
result = subprocess.run([sys.executable, p], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
os.unlink(p)

# parse log lines from stdout
stdout = result.stdout.decode("utf-8", errors="replace")
for line in stdout.splitlines():
    if not line.startswith("["):
        print(line, flush=True)

idx = stdout.rfind("[{")
if idx == -1:
    idx = stdout.rfind("[")
candidates = json.loads(stdout[idx:]) if idx != -1 else []
print(f"\nTotal short candidates: {len(candidates)}", flush=True)

if candidates:
    # Try downloading the first one
    vid = candidates[0]
    print(f"\nDownloading: {vid['id']} ({vid['dur']}s) {vid['title'][:50]}", flush=True)
    
    dl_worker = f'''
import sys, json
import yt_dlp
from pathlib import Path
url = "https://www.youtube.com/watch?v={vid["id"]}"
outdir = r"{str(outdir)}"
opts = {{
    "quiet": False, "no_warnings": True, "noplaylist": True,
    "socket_timeout": 30, "retries": 2,
    "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b[height<=1080]",
    "merge_output_format": "mp4",
    "outtmpl": outdir + "/yt_%(id)s.%(ext)s",
}}
result = {{"ok": False}}
with yt_dlp.YoutubeDL(opts) as y:
    try:
        info = y.extract_info(url, download=True)
        p = y.prepare_filename(info)
        if not Path(p).exists():
            p = str(Path(p).with_suffix(".mp4"))
        if Path(p).exists():
            result = {{"ok": True, "path": p, "dur": info.get("duration",0)}}
    except Exception as ex:
        print(f"dl error: {{ex}}", flush=True)
sys.stdout.write(json.dumps(result))
'''
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(dl_worker)
        p2 = tf.name
    
    result2 = subprocess.run([sys.executable, p2], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    os.unlink(p2)
    stdout2 = result2.stdout.decode("utf-8", errors="replace")
    for line in stdout2.splitlines()[:-1]:
        print(line, flush=True)
    idx2 = stdout2.rfind("{")
    if idx2 != -1:
        dl_info = json.loads(stdout2[idx2:])
        print(f"Download result: {dl_info}", flush=True)
        if dl_info.get("ok"):
            dur, w, h, has_audio = sources.probe(dl_info["path"])
            print(f"Probe: {w}x{h} dur={dur:.1f}s has_audio={has_audio}", flush=True)
