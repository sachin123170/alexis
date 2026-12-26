"""Small JSON storage in ~/.config/alexis."""

import json
import time
import uuid

from . import config

DEFAULT_SETTINGS = {
    "mode": "wake",       # "wake" = pehle "Alexis" bolo, kaam ke baad khud so jao
                          # "always" = har baat command
    "lang": "hi-IN",
    "rate": "1.0",
    "speak": True,
    "wake_word": "alexis",
}


def _path(name: str):
    return config.home_dir() / name


def load(name: str, default):
    p = _path(name)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(name: str, data) -> None:
    p = _path(name)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def get_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    stored = load("settings.json", {})
    if isinstance(stored, dict):
        s.update(stored)
    return s


def pop_due(name: str) -> list:
    """Return items whose 'due' timestamp has passed, and remove them."""
    items = load(name, [])
    if not isinstance(items, list):
        return []
    now = time.time()
    due, rest = [], []
    for it in items:
        try:
            when = float(it.get("due", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        (due if when <= now else rest).append(it)
    if due:
        save(name, rest)
    return due


def add_item(name: str, item: dict) -> dict:
    items = load(name, [])
    if not isinstance(items, list):
        items = []
    item.setdefault("id", uuid.uuid4().hex[:8])
    items.append(item)
    save(name, items)
    return item
