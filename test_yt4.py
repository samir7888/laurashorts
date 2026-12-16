"""Raw YouTube shorts search test."""
import sys, json, subprocess, tempfile, os

worker = r'''
import sys, json
import yt_dlp

queries = ["cat fails funny #shorts", "cat fails funny shorts", "cat funny short video"]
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
            entries = res.get("entries") or [] if res else []
            for e in entries:
                vid = e.get("id")
                dur = e.get("duration") or 0
                if vid and vid not in seen and 5 <= dur <= 120:
                    seen.add(vid)
                    found.append({"id": vid, "title": e.get("title","")[:80], "dur": dur})
            print(f"query '{q}': {len(entries)} results, {sum(1 for e in entries if 5<=(e.get('duration') or 0)<=120)} short", file=sys.stderr, flush=True)
        except Exception as ex:
            print(f"error: {ex}", file=sys.stderr, flush=True)

print(f"total found: {len(found)}", file=sys.stderr, flush=True)
for f in found[:8]:
    print(f"  {f['id']} {f['dur']}s {f['title']}", file=sys.stderr, flush=True)
sys.stdout.buffer.write(json.dumps(found).encode("utf-8"))
'''

with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
    tf.write(worker)
    p = tf.name

print("Searching...", flush=True)
result = subprocess.run([sys.executable, p], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
os.unlink(p)

stderr = result.stderr.decode("utf-8", errors="replace")
print("--- STDERR ---")
print(stderr)
print(f"RC: {result.returncode}")

data = json.loads(result.stdout.decode("utf-8", errors="replace") or "[]")
print(f"\nResults back: {len(data)}")
