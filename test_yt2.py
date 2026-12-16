"""Verbose YouTube search test in subprocess."""
import sys, json, subprocess, tempfile, os
sys.path.insert(0, ".")

worker = r'''
import sys, json
import yt_dlp

query = "cat fails funny"
opts = {
    "quiet": False,   # verbose so we see what happens
    "no_warnings": False,
    "noplaylist": True,
    "socket_timeout": 30,
    "retries": 2,
    "extract_flat": True,
}
print("Starting yt-dlp search...", flush=True)
with yt_dlp.YoutubeDL(opts) as y:
    try:
        res = y.extract_info(f"ytsearch10:{query}", download=False)
        entries = res.get("entries") or [] if res else []
        print(f"entries: {len(entries)}", flush=True)
        for e in entries[:3]:
            print(f"  {e.get('id')} dur={e.get('duration')} {str(e.get('title',''))[:50]}", flush=True)
    except Exception as ex:
        print(f"ERROR: {ex}", flush=True)
sys.stdout.write("DONE")
'''

with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
    tf.write(worker)
    p = tf.name

result = subprocess.run([sys.executable, p], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
os.unlink(p)
print("STDOUT:")
print(result.stdout.decode("utf-8", errors="replace"))
print("STDERR (last 20 lines):")
stderr = result.stderr.decode("utf-8", errors="replace")
for line in stderr.splitlines()[-20:]:
    print(" ", line)
print(f"RC: {result.returncode}")
