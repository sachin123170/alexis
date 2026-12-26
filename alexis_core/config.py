"""ALEXIS config: config folder, env file, app directory."""

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent


def home_dir() -> Path:
    d = os.environ.get("ALEXIS_HOME")
    p = Path(d) if d else (Path.home() / ".config" / "alexis")
    p.mkdir(parents=True, exist_ok=True)
    return p


def env_file() -> Path:
    return home_dir() / "alexis.env"


def load_env() -> None:
    """Load KEY=VALUE lines from ~/.config/alexis/alexis.env. Real env wins."""
    f = env_file()
    if not f.exists():
        return
    try:
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


def log(msg: str) -> None:
    try:
        with open(home_dir() / "alexis.log", "a", encoding="utf-8") as fh:
            from datetime import datetime
            fh.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except OSError:
        pass
