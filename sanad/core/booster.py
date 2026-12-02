"""Booster: helps a small local model (Ollama) be faster and more reliable without changing the model.

Every part is independent and switchable in Settings (config "booster"). Pure standard library.
  route      pick the 3-6 tools that match the request (keyword scorer), not all of them
  fewshot    one short Arabic example per routed tool
  memory     only the facts and notes related to the request
  prefix     stable prompt prefix (no clock, sorted tools) so the server can reuse its prompt cache
  auto_ctx   context window sized to the prompt, in fixed steps (fewer reloads, less RAM)
  repair     parse sloppy tool calls (JSON in text, wrong quotes, name/parameters keys) and retry once
  plan       split "do A then B" requests into steps, each with its own small context
  cache      answer cache and tool-result cache for pure tools
  selfcheck  optional one-line check after risky actions (off by default)
"""
import hashlib
import json
import re
import time

DEFAULT = {"route": True, "fewshot": True, "memory": True, "prefix": True, "auto_ctx": True,
           "repair": True, "plan": True, "cache": True, "selfcheck": False, "k": 5, "max_ctx": 4096,
           "fast": True, "warm": True, "tpl": True, "stable": True}

CORE = ("calc", "fs_read", "fs_write", "note_add", "now", "remember")   # always in the prompt: fixed, so the prefix never changes

# ---------- text helpers ----------
_AR_DIAC = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def norm(s: str) -> str:
    s = _AR_DIAC.sub("", s or "").translate(_AR_DIGITS).lower()
    return s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")


def words(s: str) -> list:
    out = []
    for w in re.findall(r"[\w]+", norm(s)):
        if w.startswith("ال") and len(w) > 4:
            w = w[2:]
        for pre in ("وال", "بال", "لل"):
            if w.startswith(pre) and len(w) > len(pre) + 2:
                w = w[len(pre):]
        if len(w) > 2:
            out.append(w)
    return out


# ---------- routing ----------
EXTRA_KEYS = {  # hand-written hints (Arabic + English) added to each tool's own words
    "calc": "احسب حساب جمع طرح ضرب قسمه calculate sum multiply percent",
    "unit_convert": "حول تحويل كيلو متر ميل رطل درجه حراره convert unit",
    "now": "الان الساعه الوقت اليوم التاريخ time today",
    "date_diff": "كم يوم بين الفرق تاريخين days between",
    "date_add": "بعد يوم اضف تاريخ add days",
    "fs_list": "ملفات اعرض قائمه مجلد list files folder",
    "fs_read": "اقرا افتح محتوي ملف read open file",
    "fs_write": "اكتب انشي احفظ ملف write create save file",
    "fs_delete": "احذف امسح delete remove file",
    "note_add": "ملاحظه دون سجل note",
    "note_list": "ملاحظات الملاحظات notes",
    "remember": "تذكر احفظ معلومه remember",
    "recall": "ماذا تتذكر استرجع recall",
    "todo_add": "مهمه مهام اضف todo task",
    "todo_list": "مهامي قائمه المهام tasks list",
    "web_search": "ابحث بحث انترنت ويب جوجل search web google",
    "web_fetch": "صفحه رابط موقع افتح url page fetch",
    "word_write": "وورد مستند تقرير docx word document report",
    "zip_create": "اضغط ضغط zip compress",
    "zip_extract": "فك ضغط extract unzip",
    "hash_file": "بصمه تحقق checksum sha256 md5",
    "random_gen": "عشوائي اختر رقم قرعه random pick dice",
    "disk_usage": "قرص مساحه تخزين disk space storage",
    "clipboard_read": "الحافظه المنسوخ clipboard paste",
    "clipboard_write": "انسخ الحافظه copy clipboard",
    "shell_run": "نفذ امر شل سطر terminal command run",
    "schedule_add": "جدول كل دقيقه ساعه تلقائي schedule every",
    "text_stats": "كلمات حروف عدد اسطر count words",
    "json_pretty": "json نسق رتب format",
    "csv_stats": "csv عمود متوسط مجموع column average",
    "process_list": "عمليات برامج تعمل process running",
    "notify": "نبهني اشعار تنبيه notify notification",
    "backup_create": "نسخه احتياطيه backup",
    "diag_report": "تقرير تشخيص diagnostics",
    "csv_write": "اكتب csv جدول write csv table",
}
_IDX = {}


def _index(specs, meta):
    key = tuple(s["function"]["name"] for s in specs)
    if key in _IDX:
        return _IDX[key]
    docs, df = {}, {}
    for s in specs:
        f = s["function"]
        m = meta(f["name"])
        text = " ".join([f["name"].replace("_", " "), f["description"], m.get("ar_name", ""), m.get("ar_desc", ""), EXTRA_KEYS.get(f["name"], "")])
        ws = set(words(text))
        docs[f["name"]] = ws
        for w in ws:
            df[w] = df.get(w, 0) + 1
    n = len(specs)
    idf = {w: 1.0 + (n / c) ** 0.5 for w, c in df.items()}
    _IDX[key] = (docs, idf)
    return _IDX[key]


def route(text, specs, meta, k=5, sticky=(), always=("calc",)):
    """Top-k tools for the request. Always returns at least a few useful tools, sorted by name so the
    prompt prefix stays stable between requests."""
    docs, idf = _index(specs, meta)
    q = set(words(text))
    # also match word stems (prefix of 4+ chars) to survive Arabic/English inflection
    scores = {}
    for name, ws in docs.items():
        sc = 0.0
        for w in q:
            if w in ws:
                sc += idf.get(w, 1.0)
            else:
                for d in ws:
                    if len(w) >= 4 and len(d) >= 4 and (d.startswith(w[:4]) and w[:4] == d[:4]):
                        sc += 0.5 * idf.get(d, 1.0)
                        break
        if name in text.lower():
            sc += 5
        scores[name] = sc
    ranked = [n for n, s in sorted(scores.items(), key=lambda x: -x[1]) if s > 0][:max(1, int(k))]
    keep = list(dict.fromkeys(list(sticky) + ranked))[:max(int(k), 3) + 1]
    if len(keep) < 3:
        for n in ("fs_list", "now", "note_add", "calc"):
            if n in docs and n not in keep:
                keep.append(n)
            if len(keep) >= 3:
                break
    by = {s["function"]["name"]: s for s in specs}
    out = []
    for n in sorted(keep):
        f = dict(by[n]["function"])
        f["description"] = re.split(r"[.\n]", f["description"])[0][:90]
        out.append({"type": "function", "function": f})
    return out


# ---------- few-shot (short, Arabic) ----------
SHOTS = {
    "calc": ('كم ناتج ١٢ ضرب ٣؟', {"expression": "12*3"}),
    "now": ("كم الساعة؟", {}),
    "fs_list": ("اعرض ملفاتي", {"path": "."}),
    "fs_read": ("اقرأ ملف a.txt", {"path": "a.txt"}),
    "fs_write": ("اكتب في ملف a.txt كلمة مرحبا", {"path": "a.txt", "content": "مرحبا"}),
    "note_add": ("دوّن ملاحظة: شراء خبز", {"title": "خبز", "body": "شراء خبز"}),
    "remember": ("تذكّر أن اسمي سامي", {"fact": "اسمي سامي"}),
    "web_search": ("ابحث عن أسعار الذهب", {"query": "أسعار الذهب"}),
    "unit_convert": ("حوّل ١٠ كيلومتر إلى ميل", {"value": 10, "from_unit": "km", "to_unit": "mi"}),
    "date_diff": ("كم يوم بين 2026-01-01 و 2026-03-01؟", {"start": "2026-01-01", "end": "2026-03-01"}),
    "todo_add": ("أضف مهمة: دفع الفاتورة", {"text": "دفع الفاتورة"}),
    "text_stats": ("عدّ كلمات هذا النص: أهلا بكم", {"text": "أهلا بكم"}),
}


def fewshot(names):
    lines = []
    for n in names:
        if n in SHOTS:
            q, a = SHOTS[n]
            lines.append(f"{q} -> TOOL: {n} {json.dumps(a, ensure_ascii=False)}")
    return ("\nأمثلة:\n" + "\n".join(lines[:4])) if lines else ""


# ---------- memory retrieval ----------
def relevant(text, items, n=5):
    q = set(words(text))
    if not q:
        return []
    sc = []
    for it in items:
        w = set(words(it))
        s = len(q & w)
        if s:
            sc.append((s, it))
    return [it for _, it in sorted(sc, key=lambda x: -x[0])[:n]]


# ---------- context size ----------
def est_tokens(msgs, specs=None):
    n = len(json.dumps(msgs, ensure_ascii=False)) + (len(json.dumps(specs, ensure_ascii=False)) if specs else 0)
    return int(n / 2.5)   # Arabic and JSON are token-hungry: be generous


def auto_ctx(msgs, specs, max_tokens, ceiling=4096):
    need = est_tokens(msgs, specs) + int(max_tokens or 512)
    for step in (1024, 2048, 4096, 8192):
        if need <= step * 0.9 or step >= ceiling:
            return min(step, int(ceiling))
    return int(ceiling)


# ---------- tool-call parsing and repair ----------
CALL_RE = re.compile(r"TOOL:\s*([A-Za-z_0-9]+)\s*(\{.*\})?", re.S)


def _balanced(s, start):
    depth, instr, esc = 0, "", False
    for i in range(start, len(s)):
        c = s[i]
        if instr:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == instr:
                instr = ""
            continue
        if c in "\"'":
            instr = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    return s[start:] + "}" * max(depth, 0)   # truncated output: close it


def repair_json(s):
    """Best-effort parse of sloppy JSON from a small model. Returns a dict or None."""
    s = (s or "").strip().strip("`")
    for attempt in (s, ):
        try:
            v = json.loads(attempt)
            return v if isinstance(v, dict) else None
        except Exception:
            pass
    t = s.translate(_AR_DIGITS) if False else s
    t = t.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    t = re.sub(r"\bTrue\b", "true", t); t = re.sub(r"\bFalse\b", "false", t); t = re.sub(r"\bNone\b", "null", t)
    t = re.sub(r"'([^'\\]*)'(\s*[:,}\]])", r'"\1"\2', t)          # 'a': -> "a":   and  'x', -> "x",
    t = re.sub(r"(?<=[{,])\s*([A-Za-z_][A-Za-z_0-9]*)\s*:", r' "\1":', t)   # bare keys
    t = re.sub(r",\s*([}\]])", r"\1", t)                         # trailing commas
    for cand in (t, t + "}", t + '"}'):
        try:
            v = json.loads(cand)
            return v if isinstance(v, dict) else None
        except Exception:
            continue
    return None


def parse_call(content, tools):
    """Find one tool call in free text. Understands 'TOOL: name {json}', a bare JSON object with
    name + arguments/parameters, and a fenced block. Returns (name, args, clean) or None.
    clean=False means the text looked like a call but could not be parsed."""
    content = content or ""
    m = CALL_RE.search(content)
    if m and m.group(1) in tools:
        raw = m.group(2) or "{}"
        raw = _balanced(content, m.start(2)) if m.group(2) else raw
        args = repair_json(raw)
        return (m.group(1), args if args is not None else {}, args is not None)
    i = content.find("{")
    if i >= 0:
        obj = repair_json(_balanced(content, i))
        if obj:
            name = obj.get("name") or obj.get("tool") or obj.get("function")
            args = obj.get("arguments", obj.get("parameters", obj.get("args", {})))
            if isinstance(args, str):
                args = repair_json(args) or {}
            if isinstance(name, str) and name in tools and isinstance(args, dict):
                return (name, args, True)
            if isinstance(name, str) and name not in tools:
                return None
    fc = _fenced_or_func(content, tools)
    if fc:
        return fc
    if re.search(r"TOOL:", content):
        return ("", {}, False)
    return None


_FENCE = re.compile(r"```[a-zA-Z]*\s*\n?(.*?)```", re.S)
_FUNC = re.compile(r"^\s*([A-Za-z_][A-Za-z_0-9]*)\s*\((.*)\)\s*$", re.S)
_KW = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(\"(?:[^\"\\\\]|\\\\.)*\"|'(?:[^'\\\\]|\\\\.)*'|[^,)]+)")


def _fenced_or_func(content, tools):
    """Calls printed as text inside a code fence: ```name {json}```, ```name(a="x")``` or a bare
    name(a="x") line. Only a known tool name counts."""
    blocks = [m.group(1).strip() for m in _FENCE.finditer(content)] or [content.strip()]
    for b in blocks:
        m = re.match(r"^([A-Za-z_][A-Za-z_0-9]*)\s*[:\s]\s*(\{.*\})\s*$", b, re.S)
        if m and m.group(1) in tools:
            a = repair_json(m.group(2))
            return (m.group(1), a if a is not None else {}, a is not None)
        m = _FUNC.match(b)
        if m and m.group(1) in tools:
            args = {}
            for k, v in _KW.findall(m.group(2)):
                v = v.strip()
                if v[:1] in "\"'" and v[-1:] == v[:1]:
                    v = v[1:-1]
                else:
                    try:
                        v = json.loads(v)
                    except Exception:
                        pass
                args[k] = v
            return (m.group(1), args, True)
        if b in tools and len(blocks) == 1 and len(content.strip()) < len(b) + 12:
            return (b, {}, True)
    return None


_GREET = re.compile(r"^\s*(?:hi|hello|hey|thanks|thank you|good (?:morning|evening)|مرحبا|مرحباً|اهلا|أهلا|أهلاً|اهلين|السلام عليكم|سلام|صباح الخير|مساء الخير|شكرا|شكراً|يعطيك العافية|كيف حالك|كيفك|هلا)[\s!.؟?،,]*(?:سند|sanad)?[\s!.؟?،,]*$", re.I)


def is_chitchat(text):
    """A plain greeting or thanks: answer directly, no tools in the prompt."""
    return bool(_GREET.match(text or "")) or len((text or "").split()) <= 2 and not re.search(r"\d", text or "") and bool(_GREET.match((text or "").strip() + " "))


def junk_note(title, body):
    """Refuse empty or placeholder notes a small model makes up."""
    t, b = (title or "").strip(), (body or "").strip()
    if len(re.sub(r"\W", "", t + b)) < 4:
        return True
    return bool(re.fullmatch(r"(?i)(title|body|note|untitled|test|string|text|content|null|none|n/a|example|your note here|\.\.\.|عنوان|ملاحظة|نص)", t)
                and re.fullmatch(r"(?i)(title|body|note|untitled|test|string|text|content|null|none|n/a|example|your note here|\.\.\.|عنوان|ملاحظة|نص|)", b))


def cap_prompt(msgs, specs, limit=1500):
    """Hard cap for a small model: shrink until the estimate fits. Order: long tool results,
    old history, few-shot lines, then fewer tools. The current user turn is never cut."""
    msgs = [dict(m) for m in msgs]
    specs = list(specs)
    def over():
        return est_tokens(msgs, specs) > limit
    for m in msgs:
        if over() and m["role"] == "tool":
            m["content"] = str(m.get("content", ""))[:600]
    while over() and len(msgs) > 2 and msgs[1]["role"] in ("user", "assistant") and msgs[1] is not msgs[-1] and any(x["role"] == "user" for x in msgs[2:]):
        del msgs[1]
    if over() and msgs and msgs[0]["role"] == "system":
        parts = msgs[0]["content"].split("\n")
        while over() and len(parts) > 1:
            parts.pop()
            msgs[0]["content"] = "\n".join(parts)
    while over() and len(specs) > 2:
        specs.pop()
    if over():
        for m in msgs:
            if m["role"] in ("tool", "assistant"):
                m["content"] = str(m.get("content", ""))[:200]
    return msgs, specs


def missing_required(tool, args):
    return [r for r in tool["schema"].get("required", []) if r not in args]


# ---------- planner ----------
_SPLIT = re.compile(r"\s*(?:،\s*ثم|\bثم\b|و\s*بعدين|وبعدين|وبعد ذلك|بعد ذلك|\band then\b|\bthen\b|\n\s*\d+[.)-]\s*)\s*", re.I)


def split_steps(text, max_steps=4):
    parts = [p.strip(" ,.،؛;") for p in _SPLIT.split(text or "") if p and p.strip(" ,.،؛;")]
    return parts[:max_steps] if len(parts) > 1 else [text]


# ---------- caches ----------
PURE = {"calc", "unit_convert", "date_diff", "date_add", "hash_text", "text_stats", "base64_tool", "url_codec",
        "json_pretty", "calendar_month", "stats_basic", "regex_find", "text_diff"}
TTL_NET = {"web_search": 300, "web_fetch": 300, "http_head": 120}
_TOOL_CACHE, _ANS_CACHE = {}, {}
STATS = {"tool_hits": 0, "ans_hits": 0}
_TIMEY = re.compile(r"الان|الآن|اليوم|الساعه|الساعة|حاليا|now|today|current|latest|random|عشوائي", re.I)


def tool_cache_get(name, args):
    ttl = 10 ** 9 if name in PURE else TTL_NET.get(name)
    if not ttl:
        return None
    k = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
    v = _TOOL_CACHE.get(k)
    if v and time.time() - v[0] < ttl:
        STATS["tool_hits"] += 1
        return v[1]
    return None


def tool_cache_put(name, args, out):
    if name in PURE or name in TTL_NET:
        if len(_TOOL_CACHE) > 300:
            _TOOL_CACHE.clear()
        _TOOL_CACHE[name + json.dumps(args, sort_keys=True, ensure_ascii=False)] = (time.time(), out)


def ans_key(env, text, model, facts_sig):
    return hashlib.sha1("\x00".join([env, norm(text), model or "", facts_sig]).encode()).hexdigest()


def ans_cache_get(key, ttl=600):
    v = _ANS_CACHE.get(key)
    if v and time.time() - v[0] < ttl:
        STATS["ans_hits"] += 1
        return v[1]
    return None


def ans_cache_put(key, text, answer):
    if _TIMEY.search(text or "") or not answer:
        return
    if len(_ANS_CACHE) > 100:
        _ANS_CACHE.clear()
    _ANS_CACHE[key] = (time.time(), answer)


def prefix_overlap(a: str, b: str) -> float:
    """Share of the shorter prompt that is an identical prefix of the other (prompt-cache friendliness)."""
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i / n if n else 1.0
