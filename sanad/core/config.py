"""Global settings (language, providers). Keys may come from env vars."""
import json
import os
from . import paths

DEFAULT = {
    "language": "ar",
    "active_env": "default",
    "provider": "ollama",
    "fallback": "",   # name of a second provider used when the main one is busy or down
    "providers": {
        "ollama": {"base_url": "http://localhost:11434/v1", "model": "qwen2.5:3b", "api_key": "", "api_key_env": ""},
        "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                   "model": "gemini-flash-latest", "api_key": "", "api_key_env": "GEMINI_API_KEY"},
        "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile",
                 "api_key": "", "api_key_env": "GROQ_API_KEY"},
        "openrouter": {"base_url": "https://openrouter.ai/api/v1", "model": "meta-llama/llama-3.3-70b-instruct:free",
                       "api_key": "", "api_key_env": "OPENROUTER_API_KEY"},
        "custom": {"base_url": "", "model": "", "api_key": "", "api_key_env": "SANAD_API_KEY"},
    },
}


def _file():
    return paths.home() / "config.json"


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULT))
    f = _file()
    if f.exists():
        try:
            user = json.loads(f.read_text(encoding="utf-8"))
            for k, v in user.items():
                if k == "providers":
                    for pn, pv in v.items():
                        cfg["providers"].setdefault(pn, {}).update(pv)
                else:
                    cfg[k] = v
        except Exception:
            pass
    return cfg


def save(cfg: dict):
    f = _file()
    f.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass


def provider(cfg: dict, name: str | None = None) -> dict:
    name = name or cfg["provider"]
    p = dict(cfg["providers"].get(name, {}))
    key = p.get("api_key") or (os.environ.get(p.get("api_key_env", ""), "") if p.get("api_key_env") else "")
    p["api_key"] = key
    p["name"] = name
    return p


def public(cfg: dict) -> dict:
    """Config safe to show in the UI: keys are masked."""
    out = json.loads(json.dumps(cfg))
    for p in out["providers"].values():
        p["has_key"] = bool(p.get("api_key"))
        p["api_key"] = ""
    return out
