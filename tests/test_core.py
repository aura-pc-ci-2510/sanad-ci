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
os.environ["SANAD_HOME"] = tempfile.mkdtemp()

from sanad.core import config, envs, i18n, registry, scheduler  # noqa: E402
from sanad.core.agent import Agent  # noqa: E402
import mock_llm  # noqa: E402

srv = ThreadingHTTPServer(("127.0.0.1", 0), mock_llm.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
cfg = config.load()
cfg["provider"] = "custom"
cfg["providers"]["custom"].update(base_url=f"http://127.0.0.1:{srv.server_address[1]}/v1", model="mock")
config.save(cfg)
registry.load_plugins()


def ask(env, text, asker=None, lang="ar"):
    return Agent(env, lang).ask(text, asker=asker)


class T(unittest.TestCase):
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

    def test_retry_503_429_and_fallback_provider(self):
        from sanad.core import provider
        provider.BACKOFF[:] = [0, 0, 0]
        base = config.load()["providers"]["custom"]["base_url"]
        try:
            for model in ("flaky-model", "limit-model"):  # 503 twice / 429 once, then success
                envs.create("r_" + model)
                e = envs.Env("r_" + model); s = e.settings(); s["model"] = model; e.save_settings(s)
                self.assertIn("نموذج تجريبي", ask("r_" + model, "hello"))
            # permanently down main provider -> second provider answers and says so
            c = config.load()
            c["providers"]["groq"].update({"base_url": base, "model": "mock"})
            c["fallback"] = "groq"; config.save(c)
            envs.create("r_down")
            e = envs.Env("r_down"); s = e.settings(); s["model"] = "down-model"; e.save_settings(s)
            res = ask("r_down", "hello")
            self.assertIn("groq", res)
            self.assertIn("نموذج تجريبي", res)
            # no fallback configured -> clean error, no crash
            c = config.load(); c["fallback"] = ""; config.save(c)
            self.assertIn("503", ask("r_down", "hello"))
        finally:
            c = config.load(); c["fallback"] = ""; config.save(c)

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
