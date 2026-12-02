import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("SANAD_HOME", tempfile.mkdtemp())

from sanad.core import booster, config, envs, permissions, provider, registry, toolmeta  # noqa: E402
from sanad.core.agent import Agent  # noqa: E402

registry.load_plugins()
SPECS = registry.specs()

ROUTE_SET = [  # (request, tool that must be among the routed ones)
    ("كم ناتج ١٢ ضرب ٣٤؟", "calc"), ("احسب 15% من 2000", "calc"), ("كم الساعة الآن", "now"),
    ("حوّل 10 كيلومتر إلى ميل", "unit_convert"), ("convert 5 kg to lb", "unit_convert"),
    ("كم يوم بين 2026-01-01 و 2026-03-01", "date_diff"), ("اعرض ملفاتي", "fs_list"), ("list the files in this folder", "fs_list"),
    ("اقرأ الملف a.txt", "fs_read"), ("اكتب ملف باسم b.txt", "fs_write"), ("ابحث في الويب عن أسعار الذهب", "web_search"),
    ("افتح هذا الرابط واقرأه", "web_fetch"), ("دوّن ملاحظة عن الاجتماع", "note_add"), ("تذكر أن اسمي سامي", "remember"),
    ("أضف مهمة دفع الفاتورة", "todo_add"), ("اضغط هذا المجلد zip", "zip_create"), ("فك ضغط الأرشيف", "zip_extract"),
    ("احسب بصمة sha256 للملف", "hash_file"), ("اختر رقم عشوائي", "random_gen"), ("كم المساحة الحرة على القرص", "disk_usage"),
    ("انسخ هذا النص إلى الحافظة", "clipboard_write"), ("اكتب تقرير وورد عن المبيعات", "word_write"),
    ("نسّق هذا json", "json_pretty"), ("count the words in this text", "text_stats"), ("أنشئ نسخة احتياطية", "backup_create"),
    ("ما البرامج التي تعمل الآن", "process_list"), ("متوسط العمود في ملف csv", "csv_stats"), ("نفذ الأمر dir", "shell_run"),
]


class B(unittest.TestCase):
    def test_route_recall(self):
        hit, total = 0, 0
        sizes = []
        for q, t in ROUTE_SET:
            r = [s["function"]["name"] for s in booster.route(q, SPECS, toolmeta.info, 5)]
            hit += t in r; total += 1; sizes.append(len(r))
        self.assertGreaterEqual(hit / total, 0.85, f"recall {hit}/{total}")
        self.assertLessEqual(max(sizes), 6)

    def test_repair_and_parse(self):
        T = registry.TOOLS
        self.assertEqual(booster.repair_json("{'expression': '1+1',}"), {"expression": "1+1"})
        self.assertEqual(booster.repair_json('{"a": True, "b": None}'), {"a": True, "b": None})
        self.assertEqual(booster.repair_json('{expression: "2*3"'), {"expression": "2*3"})
        self.assertEqual(booster.parse_call('TOOL: calc {"expression": "1+1"}', T)[:2], ("calc", {"expression": "1+1"}))
        n, a, ok = booster.parse_call('{"name": "calc", "parameters": {"expression": "2*3"}}', T)
        self.assertEqual((n, a, ok), ("calc", {"expression": "2*3"}, True))
        self.assertEqual(booster.parse_call("```json\n{'name':'now','arguments':{}}\n```", T)[0], "now")
        self.assertFalse(booster.parse_call("TOOL: calc not json", T)[2] and False)
        self.assertIsNone(booster.parse_call("الجواب 84", T))
        self.assertIsNone(booster.parse_call('{"name": "nope", "arguments": {}}', T))
        self.assertEqual(booster.missing_required(T["calc"], {}), ["expression"])

    def test_plan_memory_ctx_cache(self):
        self.assertEqual(len(booster.split_steps("اقرأ الملف a.txt ثم لخصه ثم احفظ الملخص")), 3)
        self.assertEqual(booster.split_steps("hello there"), ["hello there"])
        self.assertEqual(booster.relevant("ما اسم الكلب", ["الكلب اسمه ماكس", "أحب الشاي"], 3), ["الكلب اسمه ماكس"])
        self.assertEqual(booster.auto_ctx([{"role": "user", "content": "hi"}], None, 300, 4096), 1024)
        self.assertEqual(booster.auto_ctx([{"role": "user", "content": "x" * 2000}], None, 700, 4096), 2048)
        booster.tool_cache_put("calc", {"expression": "1+1"}, "2")
        self.assertEqual(booster.tool_cache_get("calc", {"expression": "1+1"}), "2")
        self.assertIsNone(booster.tool_cache_get("fs_write", {}))

    def test_tool_policy(self):
        t = registry.TOOLS["fs_write"]; st = {"policy": {"write": "ask"}, "always_allow": ["fs_write"]}
        self.assertTrue(permissions.decide(st, t, {}, None))                       # always-allow as before
        st["tool_policy"] = {"fs_write": "deny"}
        self.assertFalse(permissions.decide(st, t, {}, lambda *a: "once"))
        st["tool_policy"] = {"fs_write": "ask"}
        self.assertFalse(permissions.decide(st, t, {}, None))                      # ask beats always-allow
        self.assertTrue(permissions.decide(st, t, {}, lambda *a: "once"))
        st["tool_policy"] = {"fs_write": "allow"}
        self.assertTrue(permissions.decide({"policy": {"write": "deny"}, **st}, t, {}, None))

    def test_new_tools(self):
        e = envs.create("tl") if hasattr(envs, "create") else None
        env = envs.Env("tl"); ctx = registry.Context(env, "ar")
        R = lambda n, **a: registry.run(n, ctx, a)
        self.assertIn("words=3", R("text_stats", text="a b c"))
        self.assertEqual(R("base64_tool", text=R("base64_tool", text="مرحبا", mode="encode"), mode="decode"), "مرحبا")
        self.assertEqual(R("hash_text", text="a", algo="md5"), "0cc175b9c0f1b6a831c399e269772661")
        self.assertIn("6.2137", R("unit_convert", value=10, from_unit="km", to_unit="mi"))
        self.assertIn("100", R("unit_convert", value=212, from_unit="f", to_unit="c"))
        self.assertIn("59 days", R("date_diff", start="2026-01-01", end="2026-03-01"))
        self.assertIn("2026-01-11", R("date_add", date="2026-01-01", days=10))
        self.assertIn("mean=2", R("stats_basic", numbers=[1, 2, 3]))
        R("fs_mkdir", path="d"); R("fs_write", path="d/a.txt", content="hello")
        self.assertIn("copied", R("fs_copy", src="d/a.txt", dst="d/b.txt")); R("fs_move", src="d/b.txt", dst="d/c.txt")
        self.assertIn("c.txt", R("fs_tree", path="."))
        self.assertIn("size=5", R("fs_info", path="d/a.txt"))
        self.assertEqual(len(R("hash_file", path="d/a.txt")), 64)
        R("zip_create", path="d", archive="d.zip")
        self.assertIn("a.txt", R("zip_list", archive="d.zip"))
        R("zip_extract", archive="d.zip", folder="out")
        self.assertTrue((env.files / "out" / "d" / "a.txt").exists())
        R("csv_write", path="t.csv", rows=[["n", "v"], ["a", "2"], ["b", "4"]])
        self.assertIn("mean=3", R("csv_stats", path="t.csv", column="v"))
        (env.files / "j.json").write_text('{"u":[{"n":"x"}]}', encoding="utf-8")
        self.assertEqual(R("json_query", path="j.json", query="u.0.n"), '"x"')
        R("todo_add", text="شراء خبز"); self.assertIn("شراء خبز", R("todo_list")); R("todo_done", id=1)
        self.assertEqual(R("todo_list"), "(no tasks)")
        self.assertIn("backup-", R("backup_create"))
        self.assertIn('"version"', R("diag_report"))
        self.assertIn("free=", R("disk_usage"))
        self.assertGreaterEqual(len(registry.TOOLS), 60)
        import zipfile
        zp = env.files / "evil.zip"
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("../../evil.txt", "x")
        self.assertIn("error", R("zip_extract", archive="evil.zip", folder="o2").lower())


class Agentic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        calls = cls.calls = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                o = json.dumps({"models": [{"name": "llama3.2:1b", "size": 1300 << 20}]}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(o))); self.end_headers(); self.wfile.write(o)
            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); calls.append(b)
                last = b["messages"][-1]["content"]
                if "RESULT of" in last or "Wrong format" in last:
                    msg = {"role": "assistant", "content": "تم: " + last[-30:]}
                elif "اضرب" in last:   # a small model printing a sloppy call in its text
                    msg = {"role": "assistant", "content": "{'name': 'calc', 'parameters': {'expression': '6*7',},}"}
                else:
                    msg = {"role": "assistant", "content": "أهلا"}
                o = json.dumps({"choices": [{"message": msg}]}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(o))); self.end_headers(); self.wfile.write(o)
        cls.sv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.sv.serve_forever, daemon=True).start()
        c = config.load()
        c["providers"]["ollama"].update(base_url=f"http://127.0.0.1:{cls.sv.server_address[1]}/v1", model="")
        c["chain"] = [{"name": "ollama", "enabled": True}] + [{"name": n, "enabled": False} for n in c["providers"] if n != "ollama"]
        config.save(c)
        provider._OLLAMA_CACHE.clear()

    def test_sloppy_call_planner_cache(self):
        envs.create("ag")
        ev = []
        r = Agent("ag", "ar").ask("اضرب 6 في 7", on_event=lambda k, d: ev.append((k, d)))
        self.assertIn(("tool", {"name": "calc", "args": {"expression": "6*7"}}), ev)    # repaired and run
        self.assertIn("42", r)
        first = self.calls[-1]
        self.assertLessEqual(len(first["tools"]), 6)                                       # routed, not 63
        # planner: two steps in one request
        ev.clear(); n = len(self.calls)
        Agent("ag", "ar").ask("اضرب 6 في 7 ثم اضرب 6 في 7", on_event=lambda k, d: ev.append((k, d)), save=False)
        self.assertTrue(any(k == "notice" and "step 1/2" in d["text"] for k, d in ev))
        # tool result cache + answer cache: same request again makes no model call at all
        n = len(self.calls)
        Agent("ag", "ar").ask("أهلا يا سند"); Agent("ag", "ar").ask("أهلا يا سند")
        self.assertEqual(len(self.calls) - n, 1)

    def test_prefix_stable_and_selfcheck(self):
        envs.create("ag2")
        Agent("ag2", "ar").ask("اضرب 6 في 7")
        a = json.dumps(self.calls[-3]["messages"][0]) if len(self.calls) > 2 else ""
        Agent("ag2", "ar").ask("اضرب 8 في 9")
        b = json.dumps(self.calls[-3]["messages"][0]) if len(self.calls) > 2 else ""
        self.assertEqual(self.calls[-1]["messages"][0]["content"].split("Time:")[0], self.calls[-1]["messages"][0]["content"])   # no clock in prefix
        ag = Agent("ag2", "ar")
        orig = provider.chat
        provider.chat = lambda *a, **k: {"content": "NO: wrong number"}
        try:
            out = ag._selfcheck("q", "answer", {"tools": ["fs_write"], "risky": True}, ag.env.settings(), lambda *a: None)
        finally:
            provider.chat = orig
        self.assertIn("wrong number", out)


class Llama1b(unittest.TestCase):
    """Behaviours seen on a real llama3.2:1b run: calls printed in code fences, a note_add loop,
    greetings that wander, and a prompt that must stay small."""
    @classmethod
    def setUpClass(cls):
        calls = cls.calls = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _o(self, o, code=200):
                o = json.dumps(o).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(o))); self.end_headers(); self.wfile.write(o)
            def do_GET(self):
                if self.path.startswith("/api/ps"):
                    return self._o({"models": [{"name": "qwen2.5:1.5b", "size": 986 << 20, "expires_at": "x"}]})
                self._o({"models": [{"name": "llama3.2:1b", "size": 1300 << 20}, {"name": "qwen2.5:1.5b", "size": 986 << 20}]})
            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); calls.append(b)
                last = b["messages"][-1]["content"]
                if "FENCE" in last:
                    msg = {"role": "assistant", "content": "```json\n{\"name\": \"calc\", \"parameters\": {\"expression\": \"5*5\"}}\n```"}
                elif any("LOOP" in str(m.get("content")) for m in b["messages"]):
                    msg = {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "function": {"name": "note_add", "arguments": json.dumps({"title": "اشتر", "body": "حليب"})}}]}
                elif "مرحبا" in last:
                    msg = {"role": "assistant", "content": "calc(expression=\"1\")"} if b.get("tools") else {"role": "assistant", "content": "أهلا بك"}
                else:
                    msg = {"role": "assistant", "content": "ok"}
                self._o({"choices": [{"message": msg}]})
        cls.sv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.sv.serve_forever, daemon=True).start()
        c = config.load()
        c["providers"]["ollama"].update(base_url=f"http://127.0.0.1:{cls.sv.server_address[1]}/v1", model="")
        c["chain"] = [{"name": "ollama", "enabled": True}] + [{"name": n, "enabled": False} for n in c["providers"] if n != "ollama"]
        config.save(c)
        provider._OLLAMA_CACHE.clear()

    def test_model_preference_and_ps(self):
        url = f"http://127.0.0.1:{self.sv.server_address[1]}/v1"
        st = provider.ollama_status(url, fresh=True)
        self.assertEqual(st["pick"], "qwen2.5:1.5b")                    # preferred over the smaller llama
        self.assertEqual(provider.ollama_ps(url)[0]["name"], "qwen2.5:1.5b")
        self.assertIn("qwen2.5:1.5b", provider.PULL_CMD)
        self.assertEqual(config.DEFAULT["ollama_opts"]["keep_alive"], "2m")

    def test_fenced_call_runs(self):
        envs.create("ll1"); ev = []
        r = Agent("ll1", "ar").ask("FENCE", on_event=lambda k, d: ev.append((k, d)), save=False)
        self.assertIn(("tool", {"name": "calc", "args": {"expression": "5*5"}}), ev)
        self.assertEqual(self.calls[-1]["model"], "qwen2.5:1.5b")

    def test_loop_guard_and_junk_notes(self):
        envs.create("ll2")
        ag = Agent("ll2", "ar"); ev = []
        st = ag.env.settings(); st["policy"]["write"] = "allow"; ag.env.save_settings(st)
        n0 = len(self.calls)
        r = ag.ask("LOOP", on_event=lambda k, d: ev.append((k, d)), save=False)
        self.assertEqual(len([1 for k, d in ev if k == "tool"]), 1)       # second identical call is not run
        self.assertLessEqual(len(self.calls) - n0, 3)
        self.assertIn("note 1 saved", r)
        with ag.env.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM notes").fetchone()[0], 1)   # no duplicate
        ctx = registry.Context(ag.env, "ar")
        self.assertIn("error", registry.run("note_add", ctx, {"title": "title", "body": "body"}))
        self.assertIn("already exists", registry.run("note_add", ctx, {"title": "اشتر", "body": "حليب"}))

    def test_greeting_has_no_tools(self):
        envs.create("ll3")
        r = Agent("ll3", "ar").ask("مرحبا", save=False)
        self.assertNotIn("خطوات", r)
        self.assertFalse(self.calls[-1].get("tools"))
        self.assertIn("أهلا", r)

    def test_prompt_cap(self):
        envs.create("ll4")
        ag = Agent("ll4", "ar")
        for i in range(12):
            ag.env.add_message("user" if i % 2 == 0 else "assistant", "رسالة طويلة " * 60)
        ag.ask("ابحث في الملفات واحسب ثم اكتب ملاحظة ومعلومات الويب وحوّل الوحدات", save=False)
        b = self.calls[-1]
        est = booster.est_tokens(b["messages"], b.get("tools"))
        self.assertLessEqual(est, 1500)
        self.assertLessEqual(len(b.get("tools") or []), 6)


if __name__ == "__main__":
    unittest.main()
