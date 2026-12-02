"""OpenAI-compatible chat client (Ollama, Gemini's OpenAI endpoint, LM Studio, ...)."""
import json
import time
import urllib.request
import urllib.error


class ProviderError(Exception):
    def __init__(self, msg, status=0):
        super().__init__(msg)
        self.status = status


BACKOFF = [0.6, 1.5, 3.5]   # seconds between retries on 429/503
RETRY_CODES = (429, 503)
PULL_CMD = "ollama pull qwen2.5:1.5b"
PREFERRED = ("qwen2.5:1.5b", "qwen2.5:3b", "qwen2.5:0.5b", "qwen2.5")   # tested: tools and Arabic work; llama3.2:1b prints calls as text and has no Arabic


def is_busy(e: "ProviderError") -> bool:
    """Provider overloaded, rate limited or unreachable: worth a retry or a fallback provider."""
    return e.status in (429, 500, 502, 503, 504) or e.status == 0


def chat(p: dict, messages, tools=None, timeout=120, on_token=None, retries=True):
    """One chat call with short automatic retries on HTTP 429/503 (honours Retry-After, capped at 8 s)."""
    for i in range((len(BACKOFF) if retries is True else int(retries)) + 1):
        try:
            return _chat_once(p, messages, tools, timeout, on_token)
        except ProviderError as e:
            if e.status not in RETRY_CODES or i >= (len(BACKOFF) if retries is True else int(retries)):
                raise
            time.sleep(min(8.0, max(BACKOFF[i], getattr(e, "retry_after", 0))))


def _chat_once(p: dict, messages, tools=None, timeout=120, on_token=None):
    if not p.get("base_url") or not p.get("model"):
        raise ProviderError("provider is not configured (base_url / model)")
    body = {"model": p["model"], "messages": messages, "temperature": p.get("temperature", 0.3)}
    if p.get("max_tokens"):
        body["max_tokens"] = p["max_tokens"]
    if p.get("extra_body"):
        body.update(p["extra_body"])
    if tools:
        body["tools"] = tools
    if on_token:
        body["stream"] = True
    req = urllib.request.Request(
        p["base_url"].rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + p["api_key"]} if p.get("api_key") else {})})
    try:
        with urllib.request.urlopen(req, timeout=p.get("timeout") or timeout) as r:
            if on_token:
                return _read_stream(r, on_token)
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        pe = ProviderError(f"HTTP {e.code}: {e.read()[:300].decode('utf-8','replace')}", e.code)
        try:
            pe.retry_after = float(e.headers.get("Retry-After") or 0)
        except Exception:
            pe.retry_after = 0
        raise pe
    except Exception as e:
        raise ProviderError(str(e))
    try:
        return data["choices"][0]["message"]
    except Exception:
        raise ProviderError("unexpected response: " + json.dumps(data)[:300])


def _read_stream(r, on_token):
    """Assemble an SSE stream of chat.completion.chunk into one message."""
    content, calls = "", {}
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        d = line[5:].strip()
        if d == "[DONE]":
            break
        try:
            delta = json.loads(d)["choices"][0].get("delta", {})
        except Exception:
            continue
        if delta.get("content"):
            content += delta["content"]
            on_token(delta["content"])
        for tc in delta.get("tool_calls") or []:
            c = calls.setdefault(tc.get("index", 0), {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            c["id"] = tc.get("id") or c["id"]
            f = tc.get("function", {})
            c["function"]["name"] += f.get("name") or ""
            c["function"]["arguments"] += f.get("arguments") or ""
    msg = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = [calls[k] for k in sorted(calls)]
    return msg


def list_models(p: dict, timeout=15):
    """Model ids from the provider's OpenAI-style /models endpoint ('models/' prefix removed)."""
    req = urllib.request.Request(p["base_url"].rstrip("/") + "/models",
                                 headers={"Authorization": "Bearer " + p["api_key"]} if p.get("api_key") else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    out = []
    for m in data.get("data") or data.get("models") or []:
        i = m.get("id") or m.get("name") or ""
        out.append(i[7:] if i.startswith("models/") else i)
    return [i for i in out if i]


_SKIP = ("lite", "image", "tts", "live", "audio", "embed", "thinking", "exp", "vision", "robotics", "computer")


def pick_flash(ids):
    """Best general 'flash' text model: stable (no preview/exp) before preview, then highest version."""
    import re

    def ver(i):
        m = re.search(r"(\d+(?:\.\d+)?)", i)
        return float(m.group(1)) if m else 0.0
    c = [i for i in ids if "flash" in i and not any(k in i for k in _SKIP)]
    if not c:
        return None
    return sorted(c, key=lambda i: (("preview" not in i), ver(i), "latest" in i, -len(i)), reverse=True)[0]


def is_model_missing(e: "ProviderError") -> bool:
    t = str(e).lower()
    return e.status == 404 or (e.status in (400, 410) and any(k in t for k in ("no longer available", "not found", "does not exist", "not supported")))


def next_provider_worthy(e: "ProviderError") -> bool:
    """Errors where another provider may well succeed: busy, rate limited, gone model, bad key, unreachable."""
    return is_busy(e) or is_model_missing(e) or e.status in (401, 403, 408)


def test(p: dict, timeout=15) -> dict:
    """Send one tiny message, no retries. Returns {ok, ms, model, error}."""
    t = time.time()
    try:
        m = chat(p, [{"role": "user", "content": "hi"}], timeout=timeout, retries=False)
        return {"ok": True, "ms": int((time.time() - t) * 1000), "model": p.get("model"), "reply": (m.get("content") or "")[:40]}
    except ProviderError as e:
        out = {"ok": False, "ms": int((time.time() - t) * 1000), "model": p.get("model"), "error": str(e)[:200], "status": e.status}
        if is_model_missing(e):
            try:
                out["models"] = list_models(p)[:8]
            except Exception:
                pass
        return out


_NOT_CHAT = ("embed", "nomic", "bge-", "minilm", "rerank", "e5-")
_OLLAMA_CACHE = {}


def ollama_status(base_url="http://127.0.0.1:11434/v1", timeout=1.5, fresh=False) -> dict:
    """Is Ollama running, and which chat models are installed? Uses its /api/tags endpoint.
    state: running | no_model | not_running. pick = the smallest installed chat model."""
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    c = _OLLAMA_CACHE.get(root)
    if c and not fresh and time.time() - c[0] < 15:
        return c[1]
    try:
        with urllib.request.urlopen(root + "/api/tags", timeout=timeout) as r:
            data = json.loads(r.read())
    except Exception:
        out = {"state": "not_running", "models": [], "pick": "", "pull": PULL_CMD}
        _OLLAMA_CACHE[root] = (time.time(), out)
        return out
    ms = []
    for m in data.get("models") or []:
        n = m.get("name") or m.get("model") or ""
        fam = ((m.get("details") or {}).get("family") or "").lower()
        if not n or any(x in n.lower() for x in _NOT_CHAT) or "bert" in fam:
            continue
        ms.append({"name": n, "size_mb": int((m.get("size") or 0) / 1048576)})
    ms.sort(key=lambda m: m["size_mb"] or 10**9)
    pick = ms[0]["name"] if ms else ""
    for pref in PREFERRED:
        hit = next((m["name"] for m in ms if m["name"] == pref or m["name"].startswith(pref + "-") or (pref == "qwen2.5" and m["name"].startswith("qwen2.5:"))), "")
        if hit:
            pick = hit
            break
    out = {"state": "running" if ms else "no_model", "models": ms, "pick": pick, "pull": PULL_CMD, "recommended": PREFERRED[0]}
    _OLLAMA_CACHE[root] = (time.time(), out)
    return out


def ollama_ps(base_url="http://127.0.0.1:11434/v1", timeout=1.5) -> list:
    """Models loaded in RAM right now (Ollama /api/ps): name, size_mb, expires_at."""
    root = base_url.rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    try:
        with urllib.request.urlopen(root + "/api/ps", timeout=timeout) as r:
            data = json.loads(r.read())
    except Exception:
        return []
    return [{"name": m.get("name") or m.get("model") or "", "size_mb": int((m.get("size") or 0) / 1048576),
             "expires_at": m.get("expires_at") or ""} for m in data.get("models") or []]


def ollama_warm(base_url, model, keep_alive="2m", num_ctx=2048, timeout=120):
    """Load the model into RAM now (empty prompt, no generation) with the same num_ctx the chat will use,
    so the first real request pays no load time and Ollama does not reload for a changed context."""
    root = base_url.rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    ka = keep_alive
    try:
        ka = int(keep_alive)
    except (TypeError, ValueError):
        pass
    req = urllib.request.Request(root + "/api/generate", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"model": model, "prompt": "", "keep_alive": ka, "options": {"num_ctx": int(num_ctx)}}).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status == 200


def ollama_unload(base_url, model, timeout=10):
    """Free the model's RAM now: Ollama's native API unloads a model when keep_alive is 0."""
    root = base_url.rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    req = urllib.request.Request(root + "/api/generate", data=json.dumps({"model": model, "keep_alive": 0}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status == 200
