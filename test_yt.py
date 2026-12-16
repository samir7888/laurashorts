"""Test YouTube via yt-dlp in subprocess isolation."""
import sys, json, subprocess, tempfile, os
sys.path.insert(0, ".")
from aurashorts import config

worker = r'''
import sys, json, random
import yt_dlp

query = "cat fails funny"
opts = {
    "quiet": True, "no_warnings": True, "noplaylist": True,
    "socket_timeout": 30, "retries": 2, "extract_flat": True,
}
found = []
with yt_dlp.YoutubeDL(opts) as y:
    for suffix in (" #shorts", ""):
        try:
            res = y.extract_info(f"ytsearch15:{query}{suffix}", download=False)
            for e in (res.get("entries") or []):
                vid, dur = e.get("id"), e.get("duration") or 0
                if vid and 5 <= dur <= 90:
                    found.append({"id": vid, "title": e.get("title","")[:60], "dur": dur})
        except Exception as ex:
            print(f"search error: {str(ex)[:100]}", flush=True)

print(f"found {len(found)} candidates", flush=True)
for f in found[:5]:
    print(f"  {f['id']} {f['dur']}s {f['title']}", flush=True)

sys.stdout.write(json.dumps(found[:5]))
'''

with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
    tf.write(worker)
    p = tf.name

print("Running YouTube search in subprocess...", flush=True)
result = subprocess.run([sys.executable, p], stdout=subprocess.PIPE, stderr=None, timeout=60)
os.unlink(p)
print(f"RC: {result.returncode}", flush=True)
if result.stdout:
    raw = result.stdout.decode("utf-8", errors="replace").strip()
    # find json
    idx = raw.rfind("[")
    if idx != -1:
        data = json.loads(raw[idx:])
        print(f"Got {len(data)} entries back", flush=True)
