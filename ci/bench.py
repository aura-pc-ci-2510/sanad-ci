"""Local overhead of Sanad, excluding the model (a mock model answers instantly)."""
import json, os, statistics as st, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
H = tempfile.mkdtemp()
env = {**os.environ, "SANAD_HOME": H, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
PORT, MP = 8777, 8778
res = {}

def call(path, body=None, tok=None):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-Sanad": "1", "Content-Type": "application/json", **({"Authorization": "Bearer " + tok} if tok else {})})
    return urllib.request.urlopen(req, timeout=30).read()

mock = subprocess.Popen([sys.executable, str(ROOT / "tests" / "mock_llm.py"), str(MP)], env=env)
time.sleep(0.5)
t0 = time.perf_counter()
srv = subprocess.Popen([sys.executable, "-m", "sanad", "--port", str(PORT), "--no-scheduler"], env=env, stdout=subprocess.DEVNULL)
while True:
    try:
        call("/api/health"); break
    except Exception:
        time.sleep(0.005)
res["startup_to_ready_ms"] = round((time.perf_counter() - t0) * 1000)
try:
    call("/api/config", {"provider": "custom", "providers": {"custom": {"base_url": f"http://127.0.0.1:{MP}/v1", "model": "mock"}}})
    call("/api/env/create", {"name": "b"})
    call("/api/env/settings", {"name": "b", "settings": {"policy": {"write": "allow", "exec": "allow"}}})
    tok = (Path(H) / "token").read_text().strip()
    def t(fn, n=20):
        xs = []
        for _ in range(n):
            a = time.perf_counter(); fn(); xs.append((time.perf_counter() - a) * 1000)
        return round(st.median(xs), 1), round(max(xs), 1)
    # baseline: the mock model alone (direct)
    def direct():
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{MP}/v1/chat/completions", data=json.dumps({"model": "m", "messages": [{"role": "user", "content": "hello"}]}).encode(), headers={"Content-Type": "application/json"})).read()
    res["mock_model_alone_ms(median,max)"] = t(direct)
    res["chat_no_tool_total_ms"] = t(lambda: call("/v1/chat/completions", {"model": "sanad:b", "messages": [{"role": "user", "content": "hello"}]}, tok))
    res["chat_with_tool_total_ms(2 model calls + write tool)"] = t(lambda: call("/v1/chat/completions", {"model": "sanad:b", "messages": [{"role": "user", "content": "write-file"}]}, tok))
    # time to first streamed token through Sanad
    def ttft():
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/chat/stream", data=json.dumps({"env": "b", "text": "hello"}).encode(), headers={"X-Sanad": "1", "Content-Type": "application/json"})
        a = time.perf_counter()
        with urllib.request.urlopen(req) as r:
            r.readline()
            return (time.perf_counter() - a) * 1000
    xs = [ttft() for _ in range(20)]
    res["stream_first_token_ms(median,max)"] = [round(st.median(xs), 1), round(max(xs), 1)]
    # each tool in-process (no model, no HTTP)
    sys.path.insert(0, str(ROOT)); os.environ["SANAD_HOME"] = H
    from sanad.core import registry, envs
    registry.load_plugins(); e = envs.Env("b"); ctx = registry.Context(e)
    (e.files / "a.md").write_text("# t\nhello world\n" * 50, encoding="utf-8")
    cases = {"fs_list": {}, "fs_read": {"path": "a.md"}, "fs_write": {"path": "x.txt", "content": "x"}, "fs_search": {"pattern": "hello"},
             "shell_run": {"command": "echo hi"}, "note_add": {"title": "a", "body": "b"}, "note_search": {"query": "a"}, "remember": {"fact": "f"},
             "recall": {}, "schedule_list": {}, "word_write": {"path": "d.docx", "markdown": "# عنوان\nنص"}, "word_read": {"path": "d.docx"},
             "calc": {"expression": "2+2"}, "kb_search": {"query": "hello"}, "now": {}, "env_info": {}}
    per = {}
    for n, a in cases.items():
        registry.run(n, ctx, a)
        xs = []
        for _ in range(10):
            s0 = time.perf_counter(); registry.run(n, ctx, a); xs.append((time.perf_counter() - s0) * 1000)
        per[n] = round(st.median(xs), 2)
    res["tool_ms_median_in_process"] = per
    res["server_ram_mb"] = json.loads(call("/api/state"))["ram_mb"]
finally:
    srv.terminate(); mock.terminate()
bare = subprocess.run([sys.executable, "-c", "pass"], env=env)
t1 = time.perf_counter(); subprocess.run([sys.executable, "-c", "pass"], env=env); res["python_bare_start_ms"] = round((time.perf_counter() - t1) * 1000)
t1 = time.perf_counter(); subprocess.run([sys.executable, "-c", "import sanad.server"], env=env); res["import_sanad_server_ms"] = round((time.perf_counter() - t1) * 1000)
print(json.dumps(res, ensure_ascii=False, indent=1))
