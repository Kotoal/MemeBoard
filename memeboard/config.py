"""Settings in config.json: in the project folder, or in %APPDATA%\\MemeBoard after setup."""
import copy
import json
import os
import sys
from pathlib import Path

from .hotkeys import NUMPAD_0, NUMPAD_DOT, is_binding

FOLDER = (Path(os.environ["APPDATA"]) / "MemeBoard" if getattr(sys, "frozen", False)
          else Path(__file__).resolve().parent.parent)
PATH = FOLDER / "config.json"
# "board" is the list of sounds: {"path": file, "key": binding or null}.
DEFAULTS = {"voice": 100, "sounds": 60, "phones_volume": 30, "mic": None, "phones": None, "hotkeys": True,
            "stop_key": [NUMPAD_0], "mute_key": [NUMPAD_DOT], "board": []}


def load(path=PATH):
    config = copy.deepcopy(DEFAULTS)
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
    for name in ("stop_key", "mute_key"):
        if name in saved and (saved[name] is None or is_binding(saved[name])):
            config[name] = saved[name]
    config["board"] = _board(saved)
    return config


def _board(saved):
    if isinstance(saved.get("board"), list):
        return [{"path": item["path"], "key": item["key"] if is_binding(item.get("key")) else None}
                for item in saved["board"] if isinstance(item, dict) and isinstance(item.get("path"), str)]
    # Versions before 1.2 had exactly nine sounds, placed like the keys of the numpad.
    old = saved["keys"] if isinstance(saved.get("keys"), dict) else {}
    return [{"path": old[digit], "key": [NUMPAD_0 + int(digit)]}
            for digit in "789456123" if isinstance(old.get(digit), str)]


def save(config, path=PATH):
    temporary = f"{path}.tmp"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(temporary).write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
