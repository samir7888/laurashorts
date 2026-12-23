"""Central settings. Everything tweakable about the look lives here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
OUT = ROOT / "out"
STATE_FILE = ROOT / "state" / "history.json"
FONT_FILE = ROOT / "assets" / "fonts" / "Montserrat.ttf"  # variable font, ExtraBold instance
EMOJI_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf",
    str(ROOT / "assets" / "fonts" / "NotoColorEmoji.ttf"),
]

# ---- canvas -------------------------------------------------------------
W, H, FPS = 1080, 1920, 30
TITLE_BAR_H = 330            # black bar at top holding the 2-line title
VIDEO_H = H - TITLE_BAR_H    # area the clips live in

# ---- colours (RGB) -------------------------------------------------------
WHITE = (255, 255, 255)
RED = (240, 32, 42)
CYAN = (25, 230, 240)
RANK_COLORS = {1: (255, 214, 10), 2: (255, 140, 0), 3: (235, 30, 40)}  # 4+ white
DIM_ALPHA = 0.55

# ---- structure -----------------------------------------------------------
N_CLIPS = int(os.getenv("N_CLIPS", "6"))
MIN_CLIPS = int(os.getenv("MIN_CLIPS", "4"))              # fewer on-topic clips than this -> no video
MIN_CLIP_SECONDS = float(os.getenv("MIN_CLIP_SECONDS", "6"))
CLIP_SECONDS = float(os.getenv("CLIP_SECONDS", "9"))      # target length when trimming a long source
MAX_CLIP_SECONDS = float(os.getenv("MAX_CLIP_SECONDS", "12"))  # shorter sources are used whole
TARGET_LUFS = -12.0

# ---- APIs ----------------------------------------------------------------
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
PEXELS_KEY = os.getenv("PEXELS_API_KEY", "")
PIXABAY_KEY = os.getenv("PIXABAY_API_KEY", "")
COVERR_KEY = os.getenv("COVERR_API_KEY", "")
GIPHY_KEY = os.getenv("GIPHY_API_KEY", "")
# Tried in this order until enough clips are found. Providers without a key are skipped silently.
SOURCE_ORDER = [s.strip() for s in os.getenv("SOURCE_ORDER", "tiktok,youtube,archive").split(",") if s.strip()]
COOKIES_FILE = os.getenv("YT_COOKIES_FILE", "")  # optional Netscape cookies.txt for yt-dlp YouTube
YTDLP_PROXY = os.getenv("YTDLP_PROXY", "")  # optional proxy, for blocked datacenter IPs
TIKTOK_COOKIES_FILE = os.getenv("TIKTOK_COOKIES_FILE", "")  # optional cookies.txt for TikTok downloads
