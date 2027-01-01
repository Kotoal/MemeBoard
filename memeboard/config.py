"""Settings in config.json next to the program."""
import json
import os
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "config.json"
DEFAULTS = {"voice": 100, "sounds": 60, "phones_volume": 30,
            "mic": None, "phones": None, "hotkeys": True, "keys": {}}


def load(path=PATH):
    config = dict(DEFAULTS, keys={})
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return config
    except (OSError, ValueError):
        # Keep the damaged file: the list of sounds may still be readable in it.
        os.replace(path, f"{path}.bad")
        return config
    if not isinstance(saved, dict):
        return config
    for name in ("voice", "sounds", "phones_volume"):
        if isinstance(saved.get(name), (int, float)):
            config[name] = min(max(int(saved[name]), 0), 200)
    for name in ("mic", "phones"):
        if isinstance(saved.get(name), str):
            config[name] = saved[name]
    config["hotkeys"] = bool(saved.get("hotkeys", True))
    if isinstance(saved.get("keys"), dict):
        config["keys"] = {key: value for key, value in saved["keys"].items()
                          if key in tuple("123456789") and isinstance(value, str)}
    return config


def save(config, path=PATH):
    temporary = f"{path}.tmp"
    Path(temporary).write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
