"""Global settings (language, providers). Keys may come from env vars."""
import json
import os
from . import paths

DEFAULT = {
    "language": "ar",
    "active_env": "default",
    "provider": "ollama",
    "chain": [  # tried in this order; providers without a key are skipped silently
        {"name": "gemini", "enabled": True},
        {"name": "groq", "enabled": True},
        {"name": "openrouter", "enabled": True},
        {"name": "ollama", "enabled": True},
        {"name": "custom", "enabled": True},
    ],
    "gen": {"temperature": 0.3, "max_tokens": 0},                       # all providers (0 = provider default)
    "ollama_opts": {"keep_alive": "2m", "num_ctx": 2048, "temperature": 0.2, "max_tokens": 700, "timeout": 300},
    "booster": {"route": True, "fewshot": True, "memory": True, "prefix": True, "auto_ctx": True,
                "repair": True, "plan": True, "cache": True, "selfcheck": False, "k": 5, "max_ctx": 4096,
                "fast": True, "warm": True, "tpl": True, "stable": True},
    "ui": {"font": "normal", "compact": False, "theme": "dark"},
    "last_ok": "", "last_ok_ts": 0,
    "providers": {
        "ollama": {"base_url": "http://127.0.0.1:11434/v1", "model": "", "api_key": "", "api_key_env": ""},
        "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                   "model": "gemini-flash-latest", "api_key": "", "api_key_env": "GEMINI_API_KEY"},
        "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile",
                 "api_key": "", "api_key_env": "GROQ_API_KEY"},
        "openrouter": {"base_url": "https://openrouter.ai/api/v1", "model": "openrouter/free",
                       "api_key": "", "api_key_env": "OPENROUTER_API_KEY"},
        "custom": {"base_url": "", "model": "", "api_key": "", "api_key_env": "SANAD_API_KEY"},
    },
}


def _file():
    return paths.home() / "config.json"


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULT))
    f = _file()
    user_chain, user_prov = False, ""
    if f.exists():
        try:
            user = json.loads(f.read_text(encoding="utf-8"))
            user_chain = "chain" in user
            user_prov = user.get("provider") or ""
            if user_chain:
                cfg["chain"] = [c for c in user["chain"] if isinstance(c, dict) and c.get("name")]
            for k, v in user.items():
                if k == "providers":
                    for pn, pv in v.items():
                        cfg["providers"].setdefault(pn, {}).update(pv)
                elif k in ("gen", "ollama_opts", "ui", "booster") and isinstance(v, dict):
                    cfg[k].update(v)
                elif k != "chain":
                    cfg[k] = v
        except Exception:
            pass
    _migrate(cfg, user_chain, user_prov)
    return cfg


KEYLESS = ("ollama",)   # local providers that need no key
STICKY_SECONDS = 600    # how long the last working provider stays first


def _migrate(cfg, user_chain, user_prov):
    """Older configs had a single 'provider' (and 'fallback'): fold them into the chain."""
    names = [c["name"] for c in cfg["chain"]]
    for n in cfg["providers"]:
        if n not in names:
            cfg["chain"].append({"name": n, "enabled": True})
    if not user_chain:
        if user_prov in names:
            cfg["chain"].sort(key=lambda c: c["name"] != user_prov)


def usable(cfg: dict, name: str) -> bool:
    p = provider(cfg, name)
    if not p.get("base_url") or (not p.get("model") and name not in KEYLESS):   # ollama: empty model = auto
        return False
    return bool(p["api_key"]) or name in KEYLESS or "localhost" in p["base_url"] or "127.0.0.1" in p["base_url"]


def order(cfg: dict, pinned: str = "", now: float | None = None) -> list:
    """Provider names to try, in order: the environment's pinned one first, else the last working
    one (for a few minutes), then the chain order. Disabled or key-less providers are left out."""
    import time
    now = time.time() if now is None else now
    names = [c["name"] for c in cfg["chain"] if c.get("enabled", True) and usable(cfg, c["name"])]
    cloud_key = any(provider(cfg, n)["api_key"] for n in names if n not in KEYLESS)
    if not cloud_key and "ollama" in names:   # no cloud key set: the local model goes first
        names = ["ollama"] + [n for n in names if n != "ollama"]
    if pinned and pinned in cfg["providers"] and usable(cfg, pinned):
        return [pinned] + [n for n in names if n != pinned]
    lo = cfg.get("last_ok")
    if lo in names and now - float(cfg.get("last_ok_ts") or 0) < STICKY_SECONDS:
        return [lo] + [n for n in names if n != lo]
    return names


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
        p["api_key"] = ""
    for n, p in out["providers"].items():
        p["has_key"] = bool(provider(cfg, n)["api_key"])
        p["usable"] = usable(cfg, n)
    return out
