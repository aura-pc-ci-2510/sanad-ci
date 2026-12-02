"""Ollama as a runtime: size, idle RAM, load time, keep_alive, settings that cut RAM. CI evaluation only."""
import json, os, platform, shutil, subprocess, sys, time, urllib.request
from pathlib import Path
import psutil

OUT = Path(os.environ.get("SHOTS", "shots")); OUT.mkdir(parents=True, exist_ok=True)
MODEL = os.environ.get("MODEL", "llama3.2:1b")
PORT = 11500; BASE = f"http://127.0.0.1:{PORT}"

def post(path, body, timeout=600):
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=timeout).read())

def get(path):
    return json.loads(urllib.request.urlopen(BASE + path, timeout=30).read())

def rss(root):
    tot = 0
    try:
        ps = [root] + root.children(recursive=True)
        for p in ps:
            try: tot += p.memory_info().rss
            except Exception: pass
    except Exception: pass
    return round(tot / 1048576, 1)

def dirsize(p):
    p = Path(p)
    if not p.exists(): return 0
    if p.is_file(): return round(p.stat().st_size / 1048576, 1)
    return round(sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1048576, 1)

res = {"os": platform.platform(), "cores": psutil.cpu_count(), "total_ram_mb": round(psutil.virtual_memory().total / 1048576)}
exe = shutil.which("ollama"); res["exe"] = exe
res["install_mb"] = {"ollama_exe": dirsize(exe)}
for extra in ["/usr/local/lib/ollama", "/usr/lib/ollama", str(Path(exe).parent / "lib" / "ollama")]:
    if Path(extra).exists(): res["install_mb"][extra] = dirsize(extra)
res["model_files_mb"] = {}
for d in [Path.home() / ".ollama" / "models", Path("/usr/share/ollama/.ollama/models")]:
    if d.exists(): res["model_files_mb"][str(d)] = dirsize(d)
res["version"] = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip()[:200]

CONFIGS = {
    "default": ({}, {}),
    "ctx2048": ({}, {"num_ctx": 2048}),
    "ctx8192": ({}, {"num_ctx": 8192}),
    "tuned_ctx2048_par1_flash_kvq8": ({"OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1", "OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}, {"num_ctx": 2048}),
}
res["configs"] = {}
for name, (envx, opts) in CONFIGS.items():
    env = {**os.environ, "OLLAMA_HOST": f"127.0.0.1:{PORT}", **envx}
    t0 = time.perf_counter()
    srv = subprocess.Popen([exe, "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root = psutil.Process(srv.pid); c = {}
    try:
        while True:
            try: get("/api/version"); break
            except Exception: time.sleep(0.05)
        c["server_start_s"] = round(time.perf_counter() - t0, 2)
        time.sleep(2)
        c["idle_no_model_mb"] = rss(root)
        c["idle_cpu_pct_of_one_core_5s"] = round(psutil.Process(srv.pid).cpu_percent(interval=5), 2)
        t1 = time.perf_counter()
        r = post("/api/generate", {"model": MODEL, "prompt": "hello", "stream": False, "keep_alive": "20s", "options": {**opts, "num_predict": 16}})
        c["cold_first_request_s"] = round(time.perf_counter() - t1, 2)
        c["load_duration_s"] = round(r.get("load_duration", 0) / 1e9, 2)
        c["after_load_mb"] = rss(root)
        ps = get("/api/ps")["models"]
        if ps: c["ps"] = {"size_mb": round(ps[0].get("size", 0) / 1048576), "size_vram_mb": round(ps[0].get("size_vram", 0) / 1048576), "context_length": ps[0].get("context_length")}
        t2 = time.perf_counter()
        r = post("/api/generate", {"model": MODEL, "prompt": "اكتب جملتين عن القراءة", "stream": False, "keep_alive": "6s", "options": {**opts, "num_predict": 60}})
        c["warm_request_s"] = round(time.perf_counter() - t2, 2)
        c["prompt_eval_tok_s"] = round(r.get("prompt_eval_count", 0) / max(r.get("prompt_eval_duration", 1) / 1e9, 1e-6), 1)
        c["gen_tok_s"] = round(r.get("eval_count", 0) / max(r.get("eval_duration", 1) / 1e9, 1e-6), 1)
        c["after_warm_mb"] = rss(root)
        time.sleep(12)
        c["still_loaded_after_keepalive"] = bool(get("/api/ps")["models"])
        c["after_unload_mb"] = rss(root)
    except Exception as ex:
        c["error"] = str(ex)[:300]
    finally:
        srv.terminate()
        try: srv.wait(10)
        except Exception: srv.kill()
    res["configs"][name] = c
    print(name, json.dumps(c), flush=True)

# API comparison on one default server: native /api/chat vs OpenAI-compatible /v1, and tool calling
env = {**os.environ, "OLLAMA_HOST": f"127.0.0.1:{PORT}"}
srv = subprocess.Popen([exe, "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
api = {}
try:
    while True:
        try: get("/api/version"); break
        except Exception: time.sleep(0.05)
    post("/api/generate", {"model": MODEL, "prompt": "hi", "stream": False, "keep_alive": "5m", "options": {"num_predict": 4}})
    tools = [{"type": "function", "function": {"name": "calc", "description": "Evaluate an arithmetic expression", "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}}]
    q = [{"role": "user", "content": "What is 84 * 12? Use the calc tool."}]
    for label, fn in [
        ("native_api_chat", lambda: post("/api/chat", {"model": MODEL, "messages": q, "tools": tools, "stream": False, "options": {"num_ctx": 2048}})),
        ("openai_v1_chat", lambda: post("/v1/chat/completions", {"model": MODEL, "messages": q, "tools": tools, "stream": False})),
    ]:
        xs = []; last = None
        for _ in range(3):
            a = time.perf_counter()
            try: last = fn()
            except Exception as ex: last = {"error": str(ex)[:200]}
            xs.append(round(time.perf_counter() - a, 2))
        msg = (last.get("message") or (last.get("choices") or [{}])[0].get("message") or {}) if isinstance(last, dict) else {}
        api[label] = {"latency_s": xs, "tool_calls": msg.get("tool_calls"), "content": (msg.get("content") or "")[:200]}
    a = time.perf_counter()
    r = urllib.request.Request(BASE + "/api/chat", data=json.dumps({"model": MODEL, "messages": [{"role": "user", "content": "hello"}], "stream": True, "options": {"num_predict": 20}}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as f:
        f.readline(); api["native_stream_first_chunk_s"] = round(time.perf_counter() - a, 3)
    api["openai_models_list"] = [m["id"] for m in json.loads(urllib.request.urlopen(BASE + "/v1/models", timeout=30).read())["data"]]
    api["native_tags"] = [m["name"] for m in get("/api/tags")["models"]]
except Exception as ex:
    api["error"] = str(ex)[:300]
finally:
    srv.terminate()
res["api"] = api
(OUT / f"ollama-runtime-{platform.system().lower()}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
print(json.dumps(res["api"])[:1500])
