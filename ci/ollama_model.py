"""Analyze llama3.2:1b, build sanad-mini (Modelfile variant), compare on the same prompts. CI evaluation only."""
import json, os, platform, re, subprocess, time, urllib.request
from pathlib import Path
OUT = Path(os.environ.get("SHOTS", "shots")); OUT.mkdir(parents=True, exist_ok=True)
B = "http://127.0.0.1:11434"
def post(path, body, timeout=600):
    r = urllib.request.Request(B + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=timeout).read())
res = {}
show = post("/api/show", {"model": "llama3.2:1b"})
mi = show.get("model_info", {})
res["base_info"] = {"details": show.get("details"), "license_head": (show.get("license") or "")[:300], "parameters": show.get("parameters"),
                    "capabilities": show.get("capabilities"),
                    "model_info": {k: v for k, v in mi.items() if not k.startswith("tokenizer.ggml.") or k in ("tokenizer.ggml.model",)}}
subprocess.run(["ollama", "create", "sanad-mini", "-f", str(Path(__file__).parent / "Modelfile.sanad-mini")], check=True)
res["mini_info"] = {"details": post("/api/show", {"model": "sanad-mini"}).get("details")}
tools = [{"type": "function", "function": {"name": "note_add", "description": "Save a note", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}}, "required": ["title", "body"]}}},
         {"type": "function", "function": {"name": "calc", "description": "Evaluate an arithmetic expression", "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}},
         {"type": "function", "function": {"name": "fs_write", "description": "Write a text file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}}]
AR = ["مرحبا، عرّفني بنفسك في جملة واحدة", "ما هي عاصمة مصر؟", "اكتب جملتين عن أهمية القراءة", "ترجم إلى الإنجليزية: أنا أحب القهوة في الصباح",
      "كم يساوي 17 ضرب 6؟ أجب بالرقم فقط", "اشرح لي ما هو الذكاء الاصطناعي لطفل عمره عشر سنوات"]
TL = [("note", "احفظ ملاحظة عنوانها المشتريات ونصها: حليب وبيض وخبز", "note_add"), ("calc", "احسب 84 ضرب 12", "calc"),
      ("file", "اكتب ملفا اسمه hello.txt فيه كلمة مرحبا", "fs_write"), ("note_en", "Save a note titled Groceries with the text: milk, eggs, bread", "note_add"),
      ("no_tool", "ما هي عاصمة فرنسا؟", None)]
def arabic_ratio(s):
    letters = [c for c in s if c.isalpha()]
    return round(sum('\u0600' <= c <= '\u06ff' for c in letters) / len(letters), 2) if letters else 0
def rep(s):
    w = s.split()
    return round(1 - len(set(w)) / len(w), 2) if len(w) > 5 else 0
out = {}
for m in ["llama3.2:1b", "sanad-mini", "qwen2.5:1.5b"]:
    r = {"arabic": [], "tools": []}
    for p in AR:
        a = time.perf_counter()
        x = post("/api/chat", {"model": m, "messages": [{"role": "user", "content": p}], "stream": False, "options": {"num_predict": 120, "num_ctx": 2048}})
        t = x["message"]["content"]
        r["arabic"].append({"prompt": p, "answer": t[:400], "s": round(time.perf_counter() - a, 2), "arabic_ratio": arabic_ratio(t), "repetition": rep(t),
                            "tok_s": round(x.get("eval_count", 0) / max(x.get("eval_duration", 1) / 1e9, 1e-6), 1)})
    for kind, p, want in TL:
        a = time.perf_counter()
        try:
            x = post("/api/chat", {"model": m, "messages": [{"role": "user", "content": p}], "tools": tools, "stream": False, "options": {"num_predict": 150, "num_ctx": 2048}})
            msg = x["message"]; tc = msg.get("tool_calls") or []
            first = tc[0]["function"] if tc else None
            ok_name = (first or {}).get("name") == want if want else (not tc)
            args = (first or {}).get("arguments") or {}
            r["tools"].append({"kind": kind, "wanted": want, "called": [t["function"]["name"] for t in tc], "args": args, "right_tool": bool(ok_name),
                               "args_complete": bool(first and all(args.get(k) for k in next(t for t in tools if t["function"]["name"] == first["name"])["function"]["parameters"]["required"])) if first and any(t["function"]["name"] == first["name"] for t in tools) else None,
                               "text": (msg.get("content") or "")[:200], "s": round(time.perf_counter() - a, 2)})
        except Exception as ex:
            r["tools"].append({"kind": kind, "error": str(ex)[:200]})
    r["summary"] = {"arabic_ratio_avg": round(sum(a["arabic_ratio"] for a in r["arabic"]) / len(r["arabic"]), 2), "repetition_avg": round(sum(a["repetition"] for a in r["arabic"]) / len(r["arabic"]), 2),
                    "tool_right": f'{sum(1 for t in r["tools"] if t.get("right_tool"))}/{len(r["tools"])}', "avg_s": round(sum(a["s"] for a in r["arabic"]) / len(r["arabic"]), 2)}
    out[m] = r
    print(m, json.dumps(r["summary"]), flush=True)
res["compare"] = out
(OUT / f"ollama-model-{platform.system().lower()}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
