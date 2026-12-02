"""Thin HTTP layer (stdlib). All logic lives in sanad.core; Aura can skip this file."""
import json
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import __version__
from .core import config, envs, i18n, registry, scheduler, sysinfo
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
        self.end_headers()
        self.wfile.write(data)

    def _local(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost", "[::1]")

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "host"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/state":
            cfg = config.load()
            return self._send(200, {
                "version": __version__, "config": config.public(cfg), "envs": envs.list_envs(),
                "languages": i18n.languages(),
                "tools": [{"name": t["name"], "risk": t["risk"], "description": t["description"]} for t in registry.TOOLS.values()],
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
        if not self._local() or self.headers.get("X-Sanad") != "1":
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"error": "bad json"})
        path = urlparse(self.path).path
        try:
            if path == "/api/chat":
                events = []
                a = Agent(body.get("env", "default"), body.get("lang"))
                ans = a.ask(body["text"], asker=make_asker(), on_event=lambda k, d: events.append({"kind": k, **d}))
                return self._send(200, {"answer": ans, "events": events, "ram_mb": sysinfo.rss_mb()})
            if path == "/api/chat/stream":
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

                def out(k, d):
                    self.wfile.write((json.dumps({"kind": k, **d}, ensure_ascii=False) + "\n").encode())
                    self.wfile.flush()
                a = Agent(body.get("env", "default"), body.get("lang"))
                ans = a.ask(body["text"], asker=make_asker(), on_event=out, on_token=True)
                out("done", {"answer": ans, "ram_mb": sysinfo.rss_mb()})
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
                for k in ("system_prompt", "provider", "model", "max_steps", "enabled_tools"):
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
                config.save(cfg)
                return self._send(200, {"ok": True})
        except Exception as e:
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})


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
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"Sanad {__version__} on http://127.0.0.1:{a.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
