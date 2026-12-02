"""Thin HTTP layer (stdlib). All logic lives in sanad.core; Aura can skip this file."""
import json
import os
import re
import secrets
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import __version__
from .core import provider as provider_mod
from .core import toolmeta
from .core import config, envs, i18n, paths, registry, scheduler, sysinfo
from .core.agent import Agent

WEB = Path(__file__).resolve().parent / "web"
PENDING: dict = {}   # id -> {"tool","args","event","answer"}
LOCK = threading.Lock()
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}


def make_asker():
    def asker(tool, args):
        pid = uuid.uuid4().hex[:8]
        item = {"tool": tool["name"], "risk": tool["risk"], "args": args, "event": threading.Event(), "answer": "deny"}
        with LOCK:
            PENDING[pid] = item
        item["event"].wait(timeout=300)
        with LOCK:
            PENDING.pop(pid, None)
        return item["answer"]
    return asker


def token() -> str:
    """Pairing token for other apps (Aura). Created once, kept in <SANAD_HOME>/token (owner-only)."""
    f = paths.home() / "token"
    if not f.exists():
        f.write_text(uuid.uuid4().hex + uuid.uuid4().hex, encoding="utf-8")
        try:
            os.chmod(f, 0o600)
        except OSError:
            pass
    return f.read_text(encoding="utf-8").strip()


def allowed_origin(origin: str) -> bool:
    if not origin:
        return False
    extra = [o.strip() for o in os.environ.get("SANAD_ORIGINS", "").split(",") if o.strip()]
    if origin in ("app://aura", *extra):
        return True
    return bool(re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin))


class _Gone(Exception):
    """The client closed the connection mid-stream; nothing more to send."""


class Quiet(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionError)):
            super().handle_error(request, client_address)


class H(BaseHTTPRequestHandler):
    server_version = "Sanad/" + __version__

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def _cors(self):
        o = self.headers.get("Origin") or ""
        if allowed_origin(o):
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")

    def do_OPTIONS(self):
        if not self._local():
            return self._send(403, {"error": "host"})
        o = self.headers.get("Origin") or ""
        self.send_response(204 if allowed_origin(o) else 403)
        if allowed_origin(o):
            self._cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-Sanad")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _bearer(self) -> bool:
        a = self.headers.get("Authorization") or ""
        return a.startswith("Bearer ") and secrets.compare_digest(a[7:].strip(), token())

    def _cross(self) -> bool:
        """True when the request comes from a page that is not Sanad's own UI."""
        o = self.headers.get("Origin") or ""
        return bool(o) and o != "http://" + (self.headers.get("Host") or "")

    def _auth(self, need_header=False) -> bool:
        """Own UI: same origin (+ X-Sanad on POST). Other apps: a valid pairing token."""
        if self._bearer():
            return True
        if self._cross():
            return False
        return (not need_header) or self.headers.get("X-Sanad") == "1"

    def _local(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost", "[::1]")

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "host"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/health":
            return self._send(200, {"ok": True, "app": "sanad", "version": __version__})
        if u.path.startswith("/v1/") and not self._bearer():
            return self._send(401, {"error": "token required"})
        if u.path.startswith("/api/") and not self._auth():
            return self._send(401, {"error": "token required"})
        if u.path == "/api/storage":
            return self._send(200, _storage())
        if u.path == "/api/ollama":
            cfg = config.load()
            st = provider_mod.ollama_status(config.provider(cfg, "ollama").get("base_url") or "http://127.0.0.1:11434/v1", fresh=True)
            ps = provider_mod.ollama_ps(config.provider(cfg, "ollama").get("base_url") or "http://127.0.0.1:11434/v1") if st["state"] != "not_running" else []
            return self._send(200, {**st, "loaded": ps, "model": cfg["providers"]["ollama"].get("model", "")})
        if u.path == "/v1/models":
            ids = ["sanad"] + ["sanad:" + n for n in envs.list_envs()]
            return self._send(200, {"object": "list", "data": [{"id": i, "object": "model", "owned_by": "sanad"} for i in ids]})
        if u.path == "/api/state":
            cfg = config.load()
            return self._send(200, {
                "version": __version__, "config": config.public(cfg), "envs": envs.list_envs(),
                "languages": i18n.languages(),
                "tools": [{"name": t["name"], "risk": t["risk"], "description": t["description"], **toolmeta.info(t["name"])} for t in registry.TOOLS.values()],
                "groups": toolmeta.GROUPS,
                "ram_mb": sysinfo.rss_mb()})
        if u.path == "/api/i18n":
            return self._send(200, i18n.load(q.get("lang", ["ar"])[0]))
        if u.path == "/api/pending":
            with LOCK:
                items = [{"id": k, "tool": v["tool"], "risk": v["risk"], "args": v["args"]} for k, v in PENDING.items()]
            return self._send(200, items)
        if u.path == "/api/history":
            return self._send(200, envs.Env(q.get("env", ["default"])[0]).history(100))
        if u.path == "/api/env":
            e = envs.Env(q.get("env", ["default"])[0])
            s = e.settings()
            files = [str(p.relative_to(e.files)) for p in e.files.rglob("*") if p.is_file()][:200]
            with e.db() as c:
                sch = [dict(r) for r in c.execute("SELECT id,prompt,every_min FROM schedules")]
                notes = [dict(r) for r in c.execute("SELECT id,title FROM notes ORDER BY id DESC LIMIT 50")]
                mem = [dict(r) for r in c.execute("SELECT id,fact FROM memory")]
            return self._send(200, {"settings": s, "files": files, "schedules": sch, "notes": notes, "memory": mem})
        p = "/index.html" if u.path == "/" else u.path
        f = (WEB / p.lstrip("/")).resolve()
        if WEB.resolve() in f.parents and f.is_file():
            return self._send(200, f.read_bytes(), MIME.get(f.suffix, "application/octet-stream"))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local():
            return self._send(403, {"error": "forbidden"})
        path0 = urlparse(self.path).path
        if path0.startswith("/v1/"):
            if not self._bearer():
                return self._send(401, {"error": {"message": "token required", "type": "auth"}})
        elif not self._auth(need_header=True):
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"error": "bad json"})
        path = urlparse(self.path).path
        try:
            if path == "/v1/chat/completions":
                return self._openai_chat(body)
            if path == "/api/chat":
                events = []
                a = Agent(body.get("env", "default"), body.get("lang"))
                ans = a.ask(body["text"], asker=make_asker(), on_event=lambda k, d: events.append({"kind": k, **d}))
                return self._send(200, {"answer": ans, "events": events, "ram_mb": sysinfo.rss_mb(), "fast": getattr(a, "last_fast", None)})
            if path == "/api/chat/stream":
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

                def out(k, d):
                    try:
                        self.wfile.write((json.dumps({"kind": k, **d}, ensure_ascii=False) + "\n").encode())
                        self.wfile.flush()
                    except (ConnectionError, OSError):   # client left (WinError 10053/10054, broken pipe)
                        raise _Gone()
                a = Agent(body.get("env", "default"), body.get("lang"))
                try:
                    ans = a.ask(body["text"], asker=make_asker(), on_event=out, on_token=True)
                    out("done", {"answer": ans, "ram_mb": sysinfo.rss_mb(), "fast": getattr(a, "last_fast", None)})
                except _Gone:
                    pass
                return
            if path == "/api/approve":
                with LOCK:
                    item = PENDING.get(body["id"])
                if item:
                    item["answer"] = body.get("answer", "deny")
                    item["event"].set()
                return self._send(200, {"ok": True})
            if path == "/api/env/create":
                e = envs.create(body["name"])
                return self._send(200, {"name": e.name})
            if path == "/api/env/delete":
                envs.delete(body["name"])
                return self._send(200, {"ok": True})
            if path == "/api/env/settings":
                e = envs.Env(body["name"])
                s = e.settings()
                for k in ("system_prompt", "provider", "model", "max_steps", "enabled_tools", "tool_policy"):
                    if k in body["settings"]:
                        s[k] = body["settings"][k]
                s["policy"].update(body["settings"].get("policy", {}))
                if "always_allow" in body["settings"]:
                    s["always_allow"] = body["settings"]["always_allow"]
                e.save_settings(s)
                return self._send(200, {"ok": True})
            if path == "/api/env/clear":
                envs.Env(body["name"]).clear_history()
                return self._send(200, {"ok": True})
            if path == "/api/config":
                cfg = config.load()
                for k in ("language", "active_env", "provider"):
                    if k in body:
                        cfg[k] = body[k]
                for pn, pv in (body.get("providers") or {}).items():
                    cur = cfg["providers"].setdefault(pn, {})
                    for k in ("base_url", "model", "api_key_env"):
                        if k in pv:
                            cur[k] = pv[k]
                    if pv.get("api_key"):
                        cur["api_key"] = pv["api_key"]
                for grp, keys in (("gen", {"temperature": float, "max_tokens": int}),
                                  ("ollama_opts", {"keep_alive": str, "num_ctx": int, "temperature": float, "max_tokens": int, "timeout": int}),
                                  ("ui", {"font": str, "compact": bool, "theme": str}),
                                  ("booster", {"route": bool, "fewshot": bool, "memory": bool, "prefix": bool, "auto_ctx": bool,
                                               "repair": bool, "plan": bool, "cache": bool, "selfcheck": bool, "fast": bool, "warm": bool, "tpl": bool, "stable": bool, "k": int, "max_ctx": int})):
                    for k, typ in keys.items():
                        if k in (body.get(grp) or {}):
                            try:
                                cfg[grp][k] = typ(body[grp][k])
                            except (TypeError, ValueError):
                                pass
                if isinstance(body.get("chain"), list):
                    seen, chain = set(), []
                    for c in body["chain"]:
                        n = c.get("name") if isinstance(c, dict) else None
                        if n in cfg["providers"] and n not in seen:
                            seen.add(n)
                            chain.append({"name": n, "enabled": bool(c.get("enabled", True))})
                    chain += [{"name": n, "enabled": True} for n in cfg["providers"] if n not in seen]
                    cfg["chain"] = chain
                for n in body.get("clear_keys") or []:
                    if n in cfg["providers"]:
                        cfg["providers"][n]["api_key"] = ""
                config.save(cfg)
                return self._send(200, {"ok": True})
            if path == "/api/config/reset":
                old = config.load()
                new = json.loads(json.dumps(config.DEFAULT))
                for n, p in old["providers"].items():   # settings reset, keys kept
                    new["providers"].setdefault(n, {})["api_key"] = p.get("api_key", "")
                new["language"] = old["language"]
                config.save(new)
                return self._send(200, {"ok": True})
            if path == "/api/env/memory/clear":
                e = envs.Env(body["name"])
                what = body.get("what")
                tbl = {"memory": "memory", "notes": "notes", "history": "messages", "schedules": "schedules"}.get(what)
                if not tbl:
                    return self._send(400, {"error": "unknown"})
                with e.db() as c:
                    c.execute(f"DELETE FROM {tbl}")
                return self._send(200, {"ok": True})
            if path == "/api/ollama/warm":
                return self._send(200, {"ok": warm_ollama(True)})
            if path == "/api/ollama/unload":
                cfg = config.load()
                st = provider_mod.ollama_status(config.provider(cfg, "ollama")["base_url"], fresh=True)
                m = cfg["providers"]["ollama"].get("model") or st["pick"]
                if st["state"] != "running" or not m:
                    return self._send(200, {"ok": False})
                try:
                    return self._send(200, {"ok": provider_mod.ollama_unload(config.provider(cfg, "ollama")["base_url"], m)})
                except Exception:
                    return self._send(200, {"ok": False})
            if path == "/api/provider/test":
                cfg = config.load()
                n = body.get("name")
                if n not in cfg["providers"]:
                    return self._send(404, {"error": "unknown provider"})
                p = config.provider(cfg, n)
                if n == "ollama":
                    stt = provider_mod.ollama_status(body.get("base_url") or p["base_url"], fresh=True)
                    if stt["state"] != "running":
                        return self._send(200, {"ok": False, "error": "ollama_" + ("not_running" if stt["state"] == "not_running" else "no_model"), "status": -1, "pull": stt["pull"]})
                    p["model"] = body.get("model") or p.get("model") or stt["pick"]
                for k in ("base_url", "model"):
                    if body.get(k):
                        p[k] = body[k]
                if body.get("api_key"):
                    p["api_key"] = body["api_key"]
                local = n in config.KEYLESS or "localhost" in p.get("base_url", "") or "127.0.0.1" in p.get("base_url", "")
                if not p.get("base_url") or not p.get("model"):
                    return self._send(200, {"ok": False, "error": "not configured", "status": -1})
                if not p["api_key"] and not local:
                    return self._send(200, {"ok": False, "error": "no key", "status": -1})
                return self._send(200, provider_mod.test(p))
        except (ConnectionError, _Gone):
            return
        except Exception as e:
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})


def _storage():
    root = paths.home()
    def size(p):
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0
    out = []
    for n in envs.list_envs():
        e = envs.Env(n)
        row = {"name": n, "files_kb": size(e.files) // 1024, "db_kb": e.db_path.stat().st_size // 1024 if e.db_path.exists() else 0}
        try:
            with e.db() as c:
                for t in ("messages", "notes", "memory", "schedules"):
                    row[t] = c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except Exception:
            pass
        out.append(row)
    return {"home": str(root), "total_kb": size(root) // 1024, "envs": out, "version": __version__}


def _openai_chat(self, body):
    """OpenAI-compatible endpoint: the whole Sanad agent behind one model name.
    model = "sanad" (active environment) or "sanad:<environment>". The client's own tools and
    history are ignored: Sanad uses its own tools, permissions and per-environment memory.
    Tool steps are written into the answer as quote lines. Permission asks wait for /api/approve."""
    msgs = body.get("messages") or []
    text = ""
    for m in reversed(msgs):
        if m.get("role") == "user":
            c = m.get("content")
            text = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            break
    if not text.strip():
        return self._send(400, {"error": {"message": "no user message"}})
    model = body.get("model") or "sanad"
    name = model.split(":", 1)[1] if ":" in model else config.load()["active_env"]
    if name not in envs.list_envs():
        return self._send(404, {"error": {"message": f"unknown environment '{name}'. Existing: {', '.join(envs.list_envs())}"}})
    steps = []
    a = Agent(name)
    ans = a.ask(text, asker=make_asker(),
                on_event=lambda k, d: steps.append(f"> \u0623\u062f\u0627\u0629: {d['name']}") if k == "tool" else None)
    out = ("\n".join(steps) + "\n\n" if steps else "") + ans
    cid = "chatcmpl-" + uuid.uuid4().hex[:12]
    if body.get("stream"):
        chunks = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": out}, "finish_reason": None}]},
                  {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
        data = "".join("data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "model": model, **c}, ensure_ascii=False) + "\n\n" for c in chunks) + "data: [DONE]\n\n"
        return self._send(200, data.encode(), "text/event-stream")
    return self._send(200, {"id": cid, "object": "chat.completion", "model": model,
                            "choices": [{"index": 0, "message": {"role": "assistant", "content": out}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})


H._openai_chat = _openai_chat


def warm_ollama(force=False):
    """Load the small model into RAM now (when Ollama is the first provider, or forced), so the first
    real request has no load time. Returns True when the model answered the warm-up."""
    try:
        cfg = config.load()
        if "ollama" not in cfg["providers"]:
            return False
        if not force and (not (cfg.get("booster") or {}).get("warm", True) or config.order(cfg)[:1] != ["ollama"]):
            return False
        pv = config.provider(cfg, "ollama")
        st = provider_mod.ollama_status(pv["base_url"], fresh=True)
        if st["state"] != "running":
            return False
        o = cfg.get("ollama_opts") or {}
        return provider_mod.ollama_warm(pv["base_url"], pv.get("model") or st["pick"], o.get("keep_alive", "2m"), int(o.get("num_ctx") or 2048))
    except Exception:
        return False


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-scheduler", action="store_true")
    a = ap.parse_args(argv)
    from .core import paths
    registry.load_plugins(paths.home() / "plugins")
    envs.Env(config.load()["active_env"])
    if not a.no_scheduler:
        scheduler.start()
    import threading
    threading.Thread(target=warm_ollama, daemon=True).start()
    srv = Quiet(("127.0.0.1", a.port), H)
    print(f"Sanad {__version__} on http://127.0.0.1:{a.port}", flush=True)
    print(f"Pairing token file (for Aura): {paths.home() / 'token'}", flush=True)
    token()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
