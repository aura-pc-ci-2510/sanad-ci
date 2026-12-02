"""Sanad with a real local model (Ollama). Not part of the product; CI evaluation only."""
import json, os, platform, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
import psutil

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("SHOTS", ROOT / "shots")).resolve(); OUT.mkdir(parents=True, exist_ok=True)
H = tempfile.mkdtemp(); PORT = 8791
MODELS = os.environ.get("MODELS", "llama3.2:1b").split(",")
OS = platform.system().lower()
env = {**os.environ, "SANAD_HOME": H, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}

def call(path, body=None, timeout=600):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-Sanad": "1", "Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout).read()

def rss(pid=None, name=None):
    seen = {}
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if (pid and p.info["pid"] == pid) or (name and name in (p.info["name"] or "").lower()):
                for q in [p] + p.children(recursive=True):
                    seen[q.pid] = q
        except Exception:
            pass
    tot = 0
    for q in seen.values():
        try: tot += q.memory_info().rss
        except Exception: pass
    return round(tot / 1048576, 1)

def chat(envname, text, pid):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/chat/stream", data=json.dumps({"env": envname, "text": text, "lang": "ar"}).encode(),
                                 headers={"X-Sanad": "1", "Content-Type": "application/json"})
    t0 = time.perf_counter(); ttft = None; ev = []; ans = ""; peak_o = 0; peak_s = 0
    with urllib.request.urlopen(req, timeout=240) as r:
        for line in r:
            if not line.strip():
                continue
            e = json.loads(line); now = time.perf_counter() - t0
            if e["kind"] == "token" and ttft is None:
                ttft = now
            if e["kind"] in ("tool", "result", "notice", "provider"):
                ev.append({k: (str(v)[:200]) for k, v in e.items()})
            if e["kind"] == "done":
                ans = e.get("answer", "")
            peak_o = max(peak_o, rss(name="ollama")); peak_s = max(peak_s, rss(pid=pid))
    return {"prompt": text[:120], "ttft_s": None if ttft is None else round(ttft, 2), "total_s": round(time.perf_counter() - t0, 2),
            "tools": [x for x in ev if "args" in x], "events": ev, "answer": ans[:600], "ollama_mb": peak_o, "sanad_mb": peak_s}

def chrome():
    for c in [os.environ.get("CHROME"), shutil.which("chrome"), shutil.which("google-chrome"), shutil.which("chromium"),
              r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]:
        if c and Path(c).exists():
            return c

def shot(name, envname):
    exe = chrome()
    if not exe: return
    prof = tempfile.mkdtemp()
    subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={prof}", "--window-size=1200,900",
                    "--virtual-time-budget=6000", f"--screenshot={OUT / (name + '.png')}", f"http://127.0.0.1:{PORT}/#env={envname}&tab=chat&lang=en"],
                   capture_output=True, timeout=90)

FILL = "The garden had many flowers and the weather was mild, so people walked slowly along the paths and talked about small things. " * 260
PROMPTS_PLAIN = [
    "hello",
    "مرحبا، عرّفني بنفسك في جملة واحدة",
    "ما هي عاصمة مصر؟",
    "ترجم إلى الإنجليزية: أنا أحب القهوة في الصباح",
    "كم يساوي 17 ضرب 6؟ أجب بالرقم فقط",
]
PROMPTS_FAST = [
    ("greet", "مرحبا"),
    ("time", "كم الساعة الآن؟"),
    ("calc", "احسب 84 * 12"),
    ("addnote", "أضف ملاحظة: شراء الحليب والبيض"),
]
PROMPTS_TOOL = [
    ("note", "Save a note titled Groceries with the text: milk, eggs, bread"),
    ("file", "اكتب ملفا اسمه hello.txt فيه كلمة مرحبا"),
    ("calc", "استخدم الأداة calc لحساب 84 * 12"),
    ("remember", "تذكر أن لوني المفضل هو الأخضر"),
    ("recall", "ما هو لوني المفضل؟ استخدم الذاكرة"),
]

srv = subprocess.Popen([sys.executable, "-m", "sanad", "--port", str(PORT), "--no-scheduler"], env=env, stdout=subprocess.DEVNULL)
results = {"os": platform.platform(), "models": {}}
try:
    for _ in range(200):
        try: call("/api/health", timeout=3); break
        except Exception: time.sleep(0.1)
    OFF = os.environ.get("OFF_MODELS", "").split(",")
    ON = {"route": True, "fewshot": True, "memory": True, "prefix": True, "auto_ctx": True, "repair": True, "plan": True, "cache": True}
    OFFB = {k: False for k in ON}
    for model in MODELS:
        BASE = dict(ON, fast=True, warm=True, tpl=True)
        PH = [("stable_on", dict(BASE, stable=True)), ("stable_off", dict(BASE, stable=False)),
              ("stable_on_2", dict(BASE, stable=True)), ("stable_off_2", dict(BASE, stable=False)),
              ("fast_tpl_off", dict(BASE, stable=True, fast=False, tpl=False))]
        for phase, bcfg in PH:
            tag = (model + "_" + phase).replace(":", "-").replace(".", "_")
            call("/api/config", {"provider": "ollama", "providers": {"ollama": {"base_url": "http://127.0.0.1:11434/v1", "model": model}},
                                 "booster": bcfg})
            ename = "m_" + tag
            call("/api/env/create", {"name": ename})
            call("/api/env/settings", {"name": ename, "settings": {"policy": {"write": "allow", "exec": "allow"}}})
            R = {"plain": [], "tools": []}
            R["fast"] = []
            for kind, p in PROMPTS_FAST:
                try: r = chat(ename, p, srv.pid)
                except Exception as ex: r = {"prompt": p, "error": str(ex)[:200]}
                r["kind"] = kind; R["fast"].append(r)
            for p in PROMPTS_PLAIN:
                try: R["plain"].append(chat(ename, p, srv.pid))
                except Exception as ex: R["plain"].append({"prompt": p, "error": str(ex)[:200]})
            for kind, p in PROMPTS_TOOL:
                try: r = chat(ename, p, srv.pid)
                except Exception as ex: r = {"prompt": p, "error": str(ex)[:200]}
                r["kind"] = kind; R["tools"].append(r)
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/env?env={ename}", headers={"X-Sanad": "1"})
                e = json.loads(urllib.request.urlopen(req, timeout=30).read()); e.pop("settings", None)
                R["env_after"] = e
                R["junk"] = {"notes": len(e.get("notes", [])), "files": e.get("files"), "memory": len(e.get("memory", []))}
            except Exception as ex:
                R["env_after"] = str(ex)[:200]
            R["ollama_tree_mb_now"] = rss(name="ollama")
            shot("ollama-" + OS + "-" + tag, ename)
            results["models"][model + " | " + phase] = R
            (OUT / f"ollama-{OS}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    results["ollama_idle_after_mb"] = rss(name="ollama"); results["sanad_after_mb"] = rss(pid=srv.pid)
finally:
    srv.terminate()
(OUT / f"ollama-{OS}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({m: {"ttft": [x.get("ttft_s") for x in r["plain"]], "total": [x.get("total_s") for x in r["plain"]]} for m, r in results["models"].items()}))
