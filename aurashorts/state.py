import json
from . import config


def load():
    try:
        d = json.loads(config.STATE_FILE.read_text())
    except Exception:  # noqa: BLE001
        d = {}
    d.setdefault("topics", [])
    d.setdefault("sources", [])
    return d


def save(d):
    config.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    d["topics"] = d["topics"][-400:]
    d["sources"] = d["sources"][-3000:]
    config.STATE_FILE.write_text(json.dumps(d, indent=1))
