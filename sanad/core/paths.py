"""Where data lives. One root folder, one sub-folder per environment."""
import os
import re
from pathlib import Path


def home() -> Path:
    root = os.environ.get("SANAD_HOME") or str(Path.home() / ".sanad")
    p = Path(root)
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_name(name: str) -> str:
    name = re.sub(r"[^\w\-\u0600-\u06FF ]", "", name or "", flags=re.UNICODE).strip()
    if not name:
        raise ValueError("bad environment name")
    return name[:48]


def env_dir(name: str) -> Path:
    d = home() / "envs" / safe_name(name)
    return d
