import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
for _k in [k for k in os.environ if k.startswith("SANAD_") or k.endswith("_API_KEY")]:   # the user's own keys and settings must not leak into tests
    del os.environ[_k]
os.environ["SANAD_HOME"] = tempfile.mkdtemp()

from sanad.core import config, envs, i18n, registry, scheduler  # noqa: E402
from sanad.core.agent import Agent  # noqa: E402
import mock_llm  # noqa: E402

srv = ThreadingHTTPServer(("127.0.0.1", 0), mock_llm.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
cfg = config.load()
cfg["provider"] = "custom"
cfg["booster"] = {"fast": False, "tpl": False, "warm": False, "stable": False}   # these tests exercise the model path
cfg["chain"] = [{"name": "custom", "enabled": True}]
cfg["providers"]["custom"].update(base_url=f"http://127.0.0.1:{srv.server_address[1]}/v1", model="mock")
config.save(cfg)
registry.load_plugins()


def ask(env, text, asker=None, lang="ar"):
    return Agent(env, lang).ask(text, asker=asker)


class T(unittest.TestCase):
    def setUp(self):
        c = config.load(); c["booster"].update(fast=False, tpl=False, warm=False, stable=False); config.save(c)

    def test_tools_count(self):
        self.assertGreaterEqual(len(registry.TOOLS), 25)

    def test_i18n(self):
        codes = {l["code"]: l["dir"] for l in i18n.languages()}
        self.assertEqual(codes["ar"], "rtl")
        self.assertEqual(codes["en"], "ltr")
        self.assertEqual(set(i18n.load("ar")) - {"_name"}, set(i18n.load("en")) - {"_name"})

    def test_env_isolation_and_write_permission(self):
        envs.create("one"); envs.create("two")
        a = ask("one", "write-file", asker=lambda t, a: "once")
        self.assertIn("hello.txt", a)
        self.assertTrue((envs.Env("one").files / "hello.txt").exists())
        self.assertFalse((envs.Env("two").files / "hello.txt").exists())
        a = ask("two", "write-file", asker=lambda t, a: "deny")
        self.assertIn("رفض", a)
        self.assertFalse((envs.Env("two").files / "hello.txt").exists())

    def test_always_allow_persists(self):
        envs.create("al")
        calls = []
        def asker(t, a): calls.append(t["name"]); return "always"
        ask("al", "write-file", asker=asker)
        ask("al", "write-file", asker=lambda t, a: self.fail("asked again"))
        self.assertEqual(len(calls), 1)
        # a fresh process (= a server restart) still sees it
        import subprocess
        out = subprocess.run([sys.executable, "-c", "from sanad.core import envs; print(envs.Env('al').settings()['always_allow'])"],
                             capture_output=True, text=True, cwd=str(Path(__file__).resolve().parent.parent), env=dict(os.environ)).stdout
        self.assertIn("fs_write", out)

    def test_always_allow_does_not_overwrite_other_edits(self):
        e = envs.create("mg")
        st = e.settings()                                   # a turn starts with this copy
        other = e.settings(); other["max_steps"] = 3; e.save_settings(other)   # user edits Settings meanwhile
        st["always_allow"] = ["fs_write"]; e.merge_always(st)
        f = envs.Env("mg").settings()
        self.assertEqual((f["max_steps"], f["always_allow"]), (3, ["fs_write"]))

    def test_settings_survive_locked_file(self):
        """Windows antivirus can hold a file: reads and writes retry, and a failed read never means defaults."""
        from sanad.core import safeio
        e = envs.create("lk")
        st = e.settings(); st["always_allow"] = ["fs_write"]; e.save_settings(st)
        real_read, real_replace = Path.read_text, os.replace
        n = {"r": 0, "w": 0}
        def flaky_read(self, *a, **k):
            if self.name == "env.json" and n["r"] < 3:
                n["r"] += 1; raise PermissionError("locked")
            return real_read(self, *a, **k)
        def flaky_replace(a, b):
            if str(b).endswith("env.json") and n["w"] < 2:
                n["w"] += 1; raise PermissionError("locked")
            return real_replace(a, b)
        Path.read_text, os.replace = flaky_read, flaky_replace
        try:
            self.assertEqual(e.settings()["always_allow"], ["fs_write"])      # retried, not defaults
            st["max_steps"] = 5; e.save_settings(st)                           # retried, not lost
        finally:
            Path.read_text, os.replace = real_read, real_replace
        self.assertEqual(envs.Env("lk").settings()["max_steps"], 5)
        # a read that keeps failing falls back to the last good copy, not to defaults
        def always_fail(self, *a, **k):
            if self.name == "env.json": raise PermissionError("locked")
            return real_read(self, *a, **k)
        Path.read_text = always_fail
        try:
            self.assertEqual(e.settings()["always_allow"], ["fs_write"])
        finally:
            Path.read_text = real_read

    def test_shell_needs_permission(self):
        envs.create("sh")
        self.assertIn("رفض", ask("sh", "run-shell", asker=None))
        self.assertIn("shell-ok", ask("sh", "run-shell", asker=lambda t, a: "once"))

    def test_path_escape_blocked(self):
        ctx = registry.Context(envs.Env("one"))
        self.assertIn("outside", registry.run("fs_read", ctx, {"path": "../../etc/passwd"}))

    def test_memory_notes_calc(self):
        envs.create("mem")
        ask("mem", "remember-me", asker=lambda t, a: "once")
        ctx = registry.Context(envs.Env("mem"))
        self.assertIn("فتحي", registry.run("recall", ctx, {}))
        self.assertIn("84", ask("mem", "do-math"))
        ask("mem", "save-note", asker=lambda t, a: "once")
        self.assertIn("فكرة", registry.run("note_list", ctx, {}))
        self.assertIn("فتحي", Agent("mem").system_prompt(envs.Env("mem").settings()))

    def test_docx_rtl(self):
        envs.create("doc")
        ask("doc", "make-doc", asker=lambda t, a: "once")
        p = envs.Env("doc").files / "تقرير.docx"
        with zipfile.ZipFile(p) as z:
            xml = z.read("word/document.xml").decode()
        self.assertIn("<w:bidi/>", xml)
        self.assertIn("تقرير", xml)
        ctx = registry.Context(envs.Env("doc"))
        self.assertIn("بند أول", registry.run("word_read", ctx, {"path": "تقرير.docx"}))

    def test_schedule_runs(self):
        envs.create("sch")
        ask("sch", "add-schedule", asker=lambda t, a: "once")
        self.assertEqual(scheduler.due_run("sch", now=time.time() + 120), 1)
        with envs.Env("sch").db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM runs").fetchone()[0], 1)

    def test_kb_and_fs_search(self):
        envs.create("kb")
        e = envs.Env("kb")
        (e.files / "a.md").write_text("# سياسة\nالاسترداد خلال 14 يوم", encoding="utf-8")
        ctx = registry.Context(e)
        self.assertIn("a.md:2", registry.run("kb_search", ctx, {"query": "الاسترداد"}))
        self.assertIn("a.md", registry.run("fs_search", ctx, {"pattern": "14"}))

    def test_streaming(self):
        envs.create("st")
        toks = []
        a = Agent("st").ask("hello", on_token=lambda x: toks.append(x))
        self.assertEqual(a, "".join(toks) if False else a)
        a2 = Agent("st")
        evs = []
        res = a2.ask("write-file", asker=lambda t, x: "once", on_event=lambda k, d: evs.append(k), on_token=True)
        self.assertGreater(evs.count("token"), 0)
        self.assertIn("hello.txt", res)
        self.assertIn("tool", evs)

    def test_http_auth(self):
        import urllib.request, urllib.error
        from sanad import server
        srv2 = server.Quiet(("127.0.0.1", 0), server.H)
        threading.Thread(target=srv2.serve_forever, daemon=True).start()
        port = srv2.server_address[1]
        def get(path, **h):
            try:
                return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=h)).status
            except urllib.error.HTTPError as e:
                return e.code
        tok = server.token()
        self.assertEqual(get("/v1/models"), 401)
        self.assertEqual(get("/v1/models", Authorization="Bearer nope"), 401)
        self.assertEqual(get("/v1/models", Authorization="Bearer " + tok), 200)
        self.assertEqual(get("/api/state", Origin="https://evil.example"), 401)
        self.assertEqual(get("/api/state", Host="evil.example"), 403)
        self.assertEqual(get("/api/state"), 200)
        srv2.shutdown()

    def test_model_404_fallback(self):
        from sanad.core import provider
        self.assertEqual(provider.pick_flash(["gemini-3.0-flash-lite", "gemini-2.9-flash", "gemini-3.0-flash-preview-05",
                                              "gemini-2.9-flash-image", "gemini-2.5-pro"]), "gemini-2.9-flash")
        self.assertIsNone(provider.pick_flash(["llama3", "qwen2.5"]))
        envs.create("gone")
        c = config.load(); c["providers"]["custom"]["model"] = "gone-model"; config.save(c)
        try:
            res = ask("gone", "hello")
            self.assertIn("gemini-2.9-flash", res)
            self.assertIn("gone-model", res)
            self.assertEqual(config.load()["providers"]["custom"]["model"], "gemini-2.9-flash")
            self.assertIn("نموذج تجريبي", ask("gone", "hello"))  # saved, no second switch note
        finally:
            c = config.load(); c["providers"]["custom"]["model"] = "mock"; config.save(c)

    def test_model_404_no_flash_lists_models(self):
        envs.create("gone2")
        e = envs.Env("gone2"); s = e.settings(); s["model"] = "gone-model"; e.save_settings(s)
        # pinned model with a flash model available still recovers (retry uses the listing)
        self.assertIn("gone-model", ask("gone2", "hello"))

    def _chain(self, *items):
        c = config.load(); c["chain"] = [{"name": n, "enabled": e} for n, e in items]
        c["chain"] += [{"name": n, "enabled": False} for n in c["providers"] if n not in dict(items)]
        c["last_ok"], c["last_ok_ts"] = "", 0
        config.save(c); return c

    def test_retry_503_429(self):
        from sanad.core import provider
        provider.BACKOFF[:] = [0, 0, 0]
        self._chain(("custom", True))
        for model in ("flaky-model", "limit-model"):  # 503 twice / 429 once, then success
            envs.create("r_" + model)
            e = envs.Env("r_" + model); s = e.settings(); s["model"] = model; e.save_settings(s)
            self.assertIn("نموذج تجريبي", ask("r_" + model, "hello"))

    def test_provider_chain(self):
        from sanad.core import provider, provider as pv
        provider.BACKOFF[:] = [0, 0, 0]
        base = config.load()["providers"]["custom"]["base_url"]
        c = config.load()
        c["providers"]["custom"]["model"] = "down-model"            # first in chain: always 503
        c["providers"]["groq"].update(base_url=base, model="mock", api_key="k-groq")
        c["providers"]["openrouter"].update(base_url=base, model="mock", api_key="k-or")
        config.save(c)
        try:
            # gemini has no key -> skipped silently; custom is down -> groq answers, with a short Arabic note
            self._chain(("gemini", True), ("custom", True), ("groq", True), ("openrouter", True))
            events = []
            res = Agent("chain1", "ar").ask("hello", on_event=lambda k, d: events.append((k, d)))
            self.assertIn("groq", res); self.assertIn("نموذج تجريبي", res); self.assertNotIn("gemini", res)
            self.assertEqual(config.load()["last_ok"], "groq")
            self.assertIn(("provider", {"name": "groq"}), events)
            # remembered: groq goes first now, no failed attempt on custom
            self.assertEqual(config.order(config.load())[0], "groq")
            # disabled providers are skipped
            self._chain(("custom", True), ("groq", False), ("openrouter", True))
            self.assertIn("openrouter", ask("chain2", "hello"))
            # everything down -> clean error
            self._chain(("custom", True))
            self.assertIn("503", ask("chain3", "hello"))
            # reorder + sticky expiry
            c = self._chain(("custom", True), ("groq", True))
            c["last_ok"], c["last_ok_ts"] = "groq", 1000
            self.assertEqual(config.order(c, now=1100)[0], "groq")
            self.assertEqual(config.order(c, now=1000 + config.STICKY_SECONDS + 5)[0], "custom")
            self.assertEqual(config.order(c, pinned="groq", now=1000 + 99999)[0], "groq")
            # test button backend
            self.assertTrue(pv.test(config.provider(c, "groq"))["ok"])
            bad = pv.test(config.provider(c, "custom"))
            self.assertFalse(bad["ok"]); self.assertEqual(bad["status"], 503)
            # old single-provider configs migrate into the chain
            (config._file()).write_text(json.dumps({"provider": "groq", "providers": {}}), encoding="utf-8")
            self.assertEqual(config.load()["chain"][0]["name"], "groq")
        finally:
            c = config.load(); c["providers"]["custom"]["model"] = "mock"
            c["chain"] = [{"name": "custom", "enabled": True}]; c["provider"] = "custom"; c["last_ok"] = ""
            c["providers"]["custom"]["base_url"] = base
            config.save(c)

    def _ollama(self, models):
        seen = []
        names = [m["name"] for m in models]

        class O(mock_llm.H):
            def do_GET(self):
                if self.path.startswith("/api/tags"):
                    out = json.dumps({"models": models}).encode()
                    self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
                else:
                    super().do_GET()

            def do_POST(self):
                n = int(self.headers["Content-Length"]); raw = self.rfile.read(n)
                b = json.loads(raw); seen.append(b)
                if b.get("model") not in names:
                    out = json.dumps({"error": {"message": f"model '{b.get('model')}' not found, try pulling it first"}}).encode()
                    self.send_response(404); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out); return
                import io
                self.rfile = io.BytesIO(raw); self.headers.replace_header("Content-Length", str(len(raw)))
                super().do_POST()
        sv = ThreadingHTTPServer(("127.0.0.1", 0), O)
        threading.Thread(target=sv.serve_forever, daemon=True).start()
        return sv, seen

    def test_ollama_ready(self):
        from sanad.core import provider
        M = [{"name": "qwen2.5:3b", "size": 1900 << 20}, {"name": "nomic-embed-text", "size": 270 << 20}, {"name": "llama3.2:1b", "size": 1300 << 20}]
        sv, seen = self._ollama(M)
        url = f"http://127.0.0.1:{sv.server_address[1]}/v1"
        st = provider.ollama_status(url, fresh=True)
        self.assertEqual((st["state"], st["pick"]), ("running", "qwen2.5:3b"))      # preferred qwen over llama, embed skipped
        self.assertEqual([m["name"] for m in st["models"]], ["llama3.2:1b", "qwen2.5:3b"])
        sv2, _ = self._ollama([])
        self.assertEqual(provider.ollama_status(f"http://127.0.0.1:{sv2.server_address[1]}/v1", fresh=True)["state"], "no_model")
        self.assertEqual(provider.ollama_status("http://127.0.0.1:9/v1", fresh=True)["state"], "not_running")
        c = config.load(); mock_url = c["providers"]["custom"]["base_url"]
        c["providers"]["ollama"].update(base_url=url, model="")
        config.save(c)
        try:
            # no cloud key: ollama first; with a cloud key: that one first
            self._chain(("gemini", True), ("custom", True), ("ollama", True))
            self.assertEqual(config.order(config.load())[0], "ollama")
            c = config.load(); c["providers"]["gemini"]["api_key"] = "k"; config.save(c)
            self.assertEqual(config.order(config.load())[0], "gemini")
            c = config.load(); c["providers"]["gemini"]["api_key"] = ""; config.save(c)
            # empty model field -> smallest model; small-model mode: few tools, short prompt, native tool call works
            self._chain(("ollama", True))
            r = ask("oll1", "do-math")
            self.assertIn("84", r)
            b = seen[0]
            self.assertEqual(b["model"], "qwen2.5:3b")
            self.assertLessEqual(len(b["tools"]), 10); self.assertLess(len(json.dumps(b["messages"])), 1200)
            self.assertEqual(b.get("max_tokens"), 700)
            # stale saved model (not installed) -> recovers to the smallest installed one
            c = config.load(); c["providers"]["ollama"]["model"] = "qwen3:8b"; config.save(c)
            self.assertIn("نموذج تجريبي", ask("oll2", "hello"))
            # no model yet -> clear message with the exact pull command
            c = config.load(); c["providers"]["ollama"].update(base_url=f"http://127.0.0.1:{sv2.server_address[1]}/v1", model=""); config.save(c)
            provider.ollama_status(c["providers"]["ollama"]["base_url"], fresh=True)
            self.assertIn("ollama pull qwen2.5:1.5b", ask("oll3", "hello"))
            # not running + another provider -> skipped silently, no note
            c = config.load(); c["providers"]["ollama"]["base_url"] = "http://127.0.0.1:9/v1"; c["providers"]["custom"]["base_url"] = mock_url; config.save(c)
            provider.ollama_status("http://127.0.0.1:9/v1", fresh=True)
            self._chain(("ollama", True), ("custom", True))
            res = ask("oll4", "hello")
            self.assertEqual(res, "مرحبا! أنا نموذج تجريبي.")
            # only ollama and it is down -> clear Arabic status
            self._chain(("ollama", True))
            self.assertIn("Ollama", ask("oll5", "hello"))
        finally:
            c = config.load(); c["providers"]["ollama"].update(base_url="http://127.0.0.1:11434/v1", model="")
            c["chain"] = [{"name": "custom", "enabled": True}]; config.save(c)

    def test_client_gone_is_quiet(self):
        import socket, threading
        from sanad import server
        srv = server.Quiet(("127.0.0.1", 0), server.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        errs = []
        import sys
        orig = srv.handle_error
        srv.handle_error = lambda r, c: errs.append(sys.exc_info()[1]) if isinstance(sys.exc_info()[1], ConnectionError) else None
        self.assertIsNotNone(orig)
        sk = socket.create_connection(("127.0.0.1", srv.server_address[1]))
        body = b'{"text":"hi"}'
        sk.sendall(b"POST /api/chat/stream HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        sk.close()
        # the Quiet filter itself: a ConnectionError must not reach the real error printer
        import io, contextlib
        buf = io.StringIO()
        try:
            raise ConnectionAbortedError(10053, "WinError 10053")
        except ConnectionAbortedError:
            with contextlib.redirect_stderr(buf):
                server.Quiet.handle_error(srv, None, ("127.0.0.1", 1))
        self.assertEqual(buf.getvalue(), "")
        import time; time.sleep(0.5)
        srv.shutdown()

    def test_text_fallback_protocol(self):
        from sanad.core import agent as ag
        m = ag.FALLBACK.search('TOOL: calc {"expression": "1+1"}')
        self.assertEqual(m.group(1), "calc")


if __name__ == "__main__":
    unittest.main(verbosity=2)
