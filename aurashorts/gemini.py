"""Tiny Gemini REST client (free tier). Returns parsed JSON or None - callers always have a fallback."""
import base64, json, time
import requests
from . import config

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def generate_json(prompt, images=(), temperature=1.0, retries=3, video=None):
    if not config.GEMINI_KEY:
        return None
    parts = [{"text": prompt}]
    for img in images:  # list of jpeg bytes
        parts.append({"inline_data": {"mime_type": "image/jpeg",
                                      "data": base64.b64encode(img).decode()}})
    if video:  # mp4 bytes
        parts.append({"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(video).decode()}})
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"temperature": temperature,
                                 "responseMimeType": "application/json"}}
    for attempt in range(retries):
        try:
            r = requests.post(URL.format(model=config.GEMINI_MODEL),
                              params={"key": config.GEMINI_KEY}, json=body, timeout=90)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(8 * (attempt + 1))
                continue
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except Exception as e:  # noqa: BLE001
            print(f"[gemini] attempt {attempt+1} failed: {e}")
            time.sleep(3)
    return None
