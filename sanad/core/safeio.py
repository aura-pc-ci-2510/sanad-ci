"""Safe small-file IO for settings and config.

Windows antivirus, indexers and editors can hold a file for a moment, so a plain write or read can
fail with PermissionError. Writes go to a temp file in the same folder and replace the target in one
step (retrying a few times); reads retry too, and a failed read falls back to the last good copy kept
in memory instead of silently returning defaults (which would forget settings such as "always allow")."""
import json
import os
import time
from pathlib import Path

_LAST = {}          # path -> last good parsed JSON (as text, so callers get a fresh copy)
_RETRIES = (0, 0.05, 0.15, 0.4, 0.8)


def write_json(path, obj):
    path = Path(path)
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    last = None
    for wait in _RETRIES:
        time.sleep(wait)
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
            os.replace(tmp, path)
            _LAST[str(path)] = text
            return
        except OSError as e:     # PermissionError on Windows when another program holds the file
            last = e
    try:
        tmp.unlink()
    except OSError:
        pass
    # last resort: direct write, so the setting is not lost
    try:
        path.write_text(text, encoding="utf-8")
        _LAST[str(path)] = text
    except OSError:
        raise last


def read_json(path, default=None):
    """Parsed JSON, or the last good copy, or default. Never raises."""
    path = Path(path)
    for wait in _RETRIES:
        time.sleep(wait)
        try:
            text = path.read_text(encoding="utf-8")
            obj = json.loads(text)
            _LAST[str(path)] = text
            return obj
        except FileNotFoundError:
            _LAST.pop(str(path), None)
            return default
        except (OSError, ValueError):
            continue
    if str(path) in _LAST:
        return json.loads(_LAST[str(path)])
    return default
