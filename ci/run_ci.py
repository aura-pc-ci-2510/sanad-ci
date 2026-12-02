"""End-to-end check for CI (works on Windows and Linux): starts the mock model and Sanad,
drives the HTTP API, takes browser screenshots and records memory use."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
OUT = Path(os.environ.get("SHOTS", ROOT / "shots"))
OUT.mkdir(parents=True, exist_ok=True)
HOME = tempfile.mkdtemp()
PORT, MPORT = 8765, 8799
env = {**os.environ, "SANAD_HOME": HOME, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}
report = {"platform": sys.platform, "python": sys.version.split()[0], "steps": [], "ram_mb": {}}


def api(path, body=None, timeout=60):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-Sanad": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def step(name, ok, note=""):
    report["steps"].append({"step": name, "ok": bool(ok), "note": note})
    print(("PASS " if ok else "FAIL ") + name, note, flush=True)


def chrome():
    for c in [os.environ.get("CHROME"), shutil.which("chrome"), shutil.which("google-chrome"),
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]:
        if c and Path(c).exists():
            return c
    return shutil.which("msedge")


def shot_mobile(name, hash_, w=390, h=780):
    """Real phone-width viewport through DevTools (Windows headless Chrome refuses narrow windows)."""
    try:
        from cdp import Phone
        ph = Phone(chrome())
        try:
            ph.open(f"http://127.0.0.1:{PORT}/#{hash_}", w, h)
            ph.shot(str(OUT / f"{name}.png"))
        finally:
            ph.close()
        f = OUT / f"{name}.png"
        step("screenshot " + name, f.exists() and f.stat().st_size > 5000, f.name)
    except Exception as e:
        step("screenshot " + name, False, repr(e))


def overflow_check():
    """Every tab must fit the screen: no horizontal overflow at 390 and 320 px."""
    from cdp import Phone, MEASURE
    ph = Phone(chrome())
    try:
        for w in (390, 320):
            for lang in ("ar", "en"):
                for tab in ("chat", "env", "tools", "settings", "guide"):
                    ph.open(f"http://127.0.0.1:{PORT}/#lang={lang}&env=%D8%B9%D9%85%D9%84&tab={tab}", w, 780, wait=1.5)
                    m = ph.js(MEASURE) or {}
                    ok = bool(m) and m.get("w") == w and m["doc"] <= w and m["body"] <= w and not m["bad"]
                    step(f"fits {w}px: {tab}-{lang}", ok, json.dumps(m))
                    if tab == "settings":
                        c = ph.js("JSON.stringify({sec:document.querySelectorAll('#sets .sec').length})")
                        if w == 390 and lang == "ar":
                            for sid, nm in (("booster", "booster"), ("tools", "tools"), ("ollama", "ollama")):
                                ph.js("document.querySelectorAll('#sets details').forEach(d=>d.open=false);var d=document.getElementById('sec-%s');d.open=true;if('%s'=='tools'){var g=d.querySelector('.tgroup');if(g)g.open=true}d.scrollIntoView();1" % (sid, sid))
                                time.sleep(0.4); ph.shot(str(OUT / f"settings-{nm}-390.png"))
                        ph.js("document.querySelectorAll('#sets details').forEach(d=>d.open=true),1")
                        time.sleep(0.5)
                        m2 = ph.js(MEASURE) or {}
                        cnt = ph.js("JSON.stringify({sec:document.querySelectorAll('#sets .sec').length,rows:document.querySelectorAll('#sets .trow').length,ar:[...document.querySelectorAll('#sets .tname b')].filter(b=>/[\\u0600-\\u06FF]/.test(b.textContent)).length})")
                        cnt = json.loads(cnt) if isinstance(cnt, str) else (cnt or {})
                        ok2 = bool(m2) and m2["doc"] <= w and m2["body"] <= w and not m2["bad"]
                        step(f"all settings sections open fit {w}px {lang}", ok2, json.dumps(m2))
                        step(f"settings built {w} {lang}", cnt.get("sec", 0) >= 9 and cnt.get("rows", 0) >= 60 and (lang != "ar" or cnt.get("ar", 0) >= 60), json.dumps(cnt))
    except Exception as e:
        step("overflow check", False, repr(e))
    finally:
        ph.close()


def shot(name, hash_="", w=1200, h=800):
    exe = chrome()
    if not exe:
        step("screenshot " + name, False, "no browser found")
        return
    f = OUT / f"{name}.png"
    prof = tempfile.mkdtemp()
    subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={prof}",
                    f"--window-size={w},{h}", "--virtual-time-budget=6000", f"--screenshot={f}",
                    f"http://127.0.0.1:{PORT}/#{hash_}"], capture_output=True, timeout=90)
    step("screenshot " + name, f.exists() and f.stat().st_size > 5000, str(f.name))


mock = subprocess.Popen([sys.executable, str(ROOT / "tests" / "mock_llm.py"), str(MPORT)], env=env)
srv = subprocess.Popen([sys.executable, "-m", "sanad", "--port", str(PORT)], env=env, cwd=str(ROOT))
try:
    for _ in range(60):
        try:
            st = api("/api/state")
            break
        except Exception:
            time.sleep(0.5)
    else:
        raise SystemExit("server did not start")
    report["ram_mb"]["idle"] = st["ram_mb"]
    step("server starts", True, f"{len(st['tools'])} tools, langs " + ",".join(l["code"] for l in st["languages"]))
    api("/api/config", {"provider": "custom", "providers": {"custom": {"base_url": f"http://127.0.0.1:{MPORT}/v1", "model": "mock"}}, "booster": {"fast": False, "tpl": False}})
    api("/api/env/create", {"name": "عمل"})
    api("/api/env/create", {"name": "personal"})
    api("/api/env/settings", {"name": "عمل", "settings": {"policy": {"write": "allow"}}})
    r = api("/api/chat", {"env": "عمل", "text": "write-file", "lang": "ar"})
    step("chat + write tool (policy allow)", "hello.txt" in r["answer"], r["answer"])
    r = api("/api/chat", {"env": "عمل", "text": "make-doc"})
    step("Arabic Word document", (Path(HOME) / "envs" / "عمل" / "files" / "تقرير.docx").exists())
    api("/api/chat", {"env": "عمل", "text": "save-note"})
    api("/api/chat", {"env": "عمل", "text": "remember-me"})
    r = api("/api/chat", {"env": "عمل", "text": "do-math"})
    step("calc tool", "84" in r["answer"], r["answer"])
    sreq = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/chat/stream", data=json.dumps({"env": "عمل", "text": "hello"}).encode(), headers={"X-Sanad": "1", "Content-Type": "application/json"})
    evs = [json.loads(l) for l in urllib.request.urlopen(sreq, timeout=60).read().decode().splitlines() if l]
    step("streaming tokens", sum(e["kind"] == "token" for e in evs) > 1 and evs[-1]["kind"] == "done", f"{len(evs)} events")
    api("/api/config", {"booster": {"fast": True}})
    t0 = time.perf_counter()
    r = api("/api/chat", {"env": "عمل", "text": "احسب 12*7"})
    dt = (time.perf_counter() - t0) * 1000
    step("fast path: calc answered without the model", "84" in r["answer"] and (r.get("fast") or {}).get("rule") == "calc", f"{dt:.1f} ms over HTTP, server {r.get('fast')}")
    sreq = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/chat/stream", data=json.dumps({"env": "عمل", "text": "مرحبا"}).encode(), headers={"X-Sanad": "1", "Content-Type": "application/json"})
    evs = [json.loads(l) for l in urllib.request.urlopen(sreq, timeout=60).read().decode().splitlines() if l]
    step("fast path: greeting streams done with badge info", evs[-1]["kind"] == "done" and bool(evs[-1].get("fast")), json.dumps(evs[-1], ensure_ascii=False)[:160])
    report["fast_ms_http"] = round(dt, 1)
    step("environment isolation", not (Path(HOME) / "envs" / "personal" / "files" / "hello.txt").exists())
    # "always allow" must survive a real server restart
    api("/api/env/create", {"name": "persist"})
    res0 = {}
    t0_ = threading.Thread(target=lambda: res0.update(api("/api/chat", {"env": "persist", "text": "write-file"}, timeout=60)))
    t0_.start()
    for _ in range(40):
        pend0 = api("/api/pending")
        if pend0:
            api("/api/approve", {"id": pend0[0]["id"], "answer": "always"})
            break
        time.sleep(0.25)
    t0_.join(30)
    saved = json.loads((Path(HOME) / "envs" / "persist" / "env.json").read_text(encoding="utf-8")).get("always_allow")
    srv.terminate(); srv.wait(10)
    srv = subprocess.Popen([sys.executable, "-m", "sanad", "--port", str(PORT)], env=env, cwd=str(ROOT))
    for _ in range(60):
        try:
            api("/api/state"); break
        except Exception:
            time.sleep(0.5)
    try:
        r2 = api("/api/chat", {"env": "persist", "text": "write-file"}, timeout=20)
        ok_re = "hello.txt" in r2["answer"] and not api("/api/pending")
    except Exception as e:
        ok_re = False; r2 = {"answer": repr(e)}
    step("always_allow persists across a server restart", ok_re and saved == ["fs_write"], f"saved={saved} answer={r2['answer'][:60]}")
    # permission prompt through the real HTTP flow
    res = {}
    t = threading.Thread(target=lambda: res.update(api("/api/chat", {"env": "personal", "text": "run-shell"}, timeout=120)))
    t.start()
    pend = []
    for _ in range(40):
        pend = api("/api/pending")
        if pend:
            break
        time.sleep(0.25)
    step("shell asks permission", bool(pend) and pend[0]["tool"] == "shell_run")
    if pend:
        shot("approval", "env=personal&tab=chat")
        api("/api/approve", {"id": pend[0]["id"], "answer": "once"})
    t.join(60)
    step("shell runs after approval", "shell-ok" in res.get("answer", ""), res.get("answer", ""))
    dom = subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tempfile.mkdtemp()}", "--virtual-time-budget=8000",
                          "--dump-dom", f"http://127.0.0.1:{PORT}/#env=%D8%B9%D9%85%D9%84&tab=chat"], capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
    step("UI script runs (labels, history rendered)", "المحادثة" in dom and "write-file" in dom and 'dir="rtl"' in dom)
    dom2 = subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tempfile.mkdtemp()}", "--virtual-time-budget=8000",
                           "--dump-dom", f"http://127.0.0.1:{PORT}/#lang=ar&env=%D8%B9%D9%85%D9%84&tab=settings"], capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
    step("settings shows provider chain (rows, password fields, test buttons)", dom2.count('class="prow') >= 4 and 'type="password"' in dom2 and "groq" in dom2 and dom2.count("mini wide") >= 4)
    ol = api("/api/ollama")
    step("ollama status endpoint", ol.get("state") in ("running", "no_model", "not_running") and "pull" in ol, ol.get("state", ""))
    step("settings shows ollama card", 'class="ostat' in dom2 and "ollama" in dom2)
    shot("chat-ar", "env=عمل&tab=chat")
    shot("environments-ar", "env=عمل&tab=env", h=1000)
    shot("tools-ar", "env=عمل&tab=tools", h=1000)
    shot("settings-ar", "env=عمل&tab=settings")
    shot("guide-ar", "env=عمل&tab=guide")
    shot("chat-en-ltr", "env=عمل&tab=chat&lang=en")
    shot_mobile("mobile-settings", "lang=ar&env=عمل&tab=settings")
    shot_mobile("mobile-ar", "lang=ar&env=عمل&tab=chat")
    overflow_check()
    report["ram_mb"]["after_use"] = api("/api/state")["ram_mb"]
    # server process memory from the OS side too
    try:
        if sys.platform.startswith("win"):
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  f"(Get-Process -Id {srv.pid}).WorkingSet64/1MB"], capture_output=True, text=True).stdout
            report["ram_mb"]["os_view_server"] = round(float(out.strip()), 1)
    except Exception as e:
        report["ram_mb"]["os_view_error"] = str(e)
finally:
    srv.terminate(); mock.terminate()
(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report["ram_mb"]))
sys.exit(0 if all(s["ok"] for s in report["steps"]) else 1)
