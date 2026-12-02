"""OpenAI-compatible chat client (Ollama, Gemini's OpenAI endpoint, LM Studio, ...)."""
import json
import urllib.request
import urllib.error


class ProviderError(Exception):
    pass


def chat(p: dict, messages, tools=None, timeout=120, on_token=None):
    if not p.get("base_url") or not p.get("model"):
        raise ProviderError("provider is not configured (base_url / model)")
    body = {"model": p["model"], "messages": messages, "temperature": 0.3}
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
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if on_token:
                return _read_stream(r, on_token)
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code}: {e.read()[:300].decode('utf-8','replace')}")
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
