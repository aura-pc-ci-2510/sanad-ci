"""Fast path: common requests never wait for the model.

A deterministic Arabic/English matcher maps a request to a tool call (or to a template answer),
runs the tool through the normal permission check, and writes the answer from the tool output
with a template. No model call, no network. Anything that does not match clearly returns None
and the normal model path takes over."""
import re
import time

from . import booster, i18n, permissions, registry

_AR = re.compile(r"[\u0600-\u06FF]")
_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _a(p):
    """Make an Arabic pattern spelling-tolerant (alef forms, ta marbuta, alef maqsura)."""
    return p.replace("ا", "[اأإآ]").replace("ة", "ه").replace("ه", "[ةه]").replace("ى", "[يى]")


PRE = _a(r"^\s*(?:(?:يا\s+)?سند[\s,،:]*)?(?:(?:من فضلك|لو سمحت|رجاء|please|pls|can you|could you|هل يمكنك|ممكن|لو تكرمت)[\s,،:]*)*")
END = r"[\s.!؟?،]*$"


def _rx(p):
    return re.compile(PRE + _a(p) + END, re.I | re.S)


UNITS = {
    "mm": "mm", "ملم": "mm", "ملليمتر": "mm", "cm": "cm", "سم": "cm", "سنتيمتر": "cm", "m": "m", "متر": "m", "meter": "m", "meters": "m",
    "km": "km", "كم": "km", "كيلومتر": "km", "كيلومترات": "km", "in": "in", "inch": "in", "بوصه": "in", "انش": "in", "ft": "ft", "feet": "ft", "foot": "ft", "قدم": "ft",
    "mi": "mi", "mile": "mi", "miles": "mi", "ميل": "mi", "g": "g", "جرام": "g", "غرام": "g", "kg": "kg", "كيلو": "kg", "كجم": "kg", "كيلوجرام": "kg", "كيلوغرام": "kg",
    "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb", "رطل": "lb", "oz": "oz", "اونصه": "oz",
    "b": "b", "kb": "kb", "mb": "mb", "gb": "gb", "tb": "tb", "ميجا": "mb", "ميجابايت": "mb", "جيجا": "gb", "جيجابايت": "gb", "كيلوبايت": "kb", "تيرابايت": "tb",
    "s": "s", "sec": "s", "ثانيه": "s", "ثواني": "s", "min": "min", "minute": "min", "minutes": "min", "دقيقه": "min", "دقائق": "min",
    "h": "h", "hour": "h", "hours": "h", "ساعه": "h", "ساعات": "h", "day": "day", "days": "day", "يوم": "day", "ايام": "day",
    "c": "c", "celsius": "c", "مئوي": "c", "مئويه": "c", "سيلزيوس": "c", "f": "f", "fahrenheit": "f", "فهرنهايت": "f", "فهرنهيت": "f", "k": "k", "kelvin": "k", "كلفن": "k",
}
_UN = {booster.norm(k): v for k, v in UNITS.items()}

WORDS_OP = [(r"\bزائد\b|\bplus\b", "+"), (r"\bناقص\b|\bminus\b", "-"), (r"\bمضروب فيdd\b", "*"),
            (r"\bضرب\b|\bفي\b|\btimes\b|\bmultiplied by\b", "*"), (r"مقسوم على|\bعلى\b|\bتقسيم\b|\bdivided by\b", "/")]
_EXPR = re.compile(r"^[0-9+\-*/().%\s]+$")

AR_DAYS = {"Monday": "الاثنين", "Tuesday": "الثلاثاء", "Wednesday": "الأربعاء", "Thursday": "الخميس", "Friday": "الجمعة", "Saturday": "السبت", "Sunday": "الأحد"}

R = []   # (name, regex, builder)


def rule(name, pattern):
    def deco(fn):
        R.append((name, _rx(pattern), fn))
        return fn
    return deco


def _clean(s):
    return (s or "").strip().strip("\"'«»“”").strip()


@rule("greet", r"(?:مرحبا|مرحبتين|اهلا|اهلين|هلا|هاي|السلام عليكم(?: ورحمه الله(?: وبركاته)?)?|سلام|صباح الخير|مساء الخير|hi|hello|hey|good (?:morning|evening|afternoon))(?:\s+(?:بك|بيك|سند|sanad))*")
def _greet(m):
    return [], "greet", {}


@rule("thanks", r"(?:شكرا(?: جزيلا| لك| ليك)?|يعطيك العافيه|جزاك الله خيرا|thanks|thank you|thx|ty)(?:\s+(?:سند|sanad|a lot|so much))*")
def _thanks(m):
    return [], "thanks", {}


@rule("how", r"(?:كيف حالك|كيفك|شلونك|اخبارك|عامل ايه|how are you|how's it going)(?:\s+(?:يا )?سند)?")
def _how(m):
    return [], "how", {}


@rule("who", r"(?:من انت|من أنت|ما اسمك|ما هو اسمك|عرف بنفسك|عرفني بنفسك|عرفنا بنفسك|who are you|what(?:'s| is) your name|introduce yourself|tell me about yourself)")
def _who(m):
    return [], "who", {}


@rule("help", r"(?:ماذا تستطيع(?: ان تفعل)?|ماذا تفعل|ايش تقدر تسوي|بماذا تساعد|ما هي قدراتك|what can you do|help|what are your (?:abilities|skills))")
def _help(m):
    return [], "help", {}


@rule("time", r"(?:كم\s+)?(?:الساعه|الوقت|التاريخ|اليوم)(?:\s+(?:الان|الان|اليوم))?|(?:ما|ما هو|ماهو|ايش|شو)\s+(?:هو\s+)?(?:الوقت|التاريخ|اليوم|الساعه)(?:\s+(?:الان|اليوم|الان))?|what(?:'s| is)?\s+(?:the\s+)?(?:time|date|day)(?:\s+(?:now|today|is it))?|(?:current\s+)?(?:time|date)(?:\s+now)?")
def _time(m):
    return [("now", {})], "time", {}


@rule("fs_list", r"(?:(?:اعرض|اظهر|ورني|show|list)\s+(?:لي\s+|me\s+)?(?:كل\s+)?(?:ال)?(?:ملفات|ملفاتي|files|my files)|ملفاتي|ls|list files|show files)")
def _fsl(m):
    return [("fs_list", {})], "fs_list", {}


@rule("fs_read", r"(?:اقرا|افتح|اعرض|read|open|show|cat)\s+(?:لي\s+|me\s+)?(?:ال)?(?:ملف|file)\s+(.+?)")
def _fsr(m):
    p = _clean(m.group(1))
    return [("fs_read", {"path": p})], "fs_read", {"path": p}


@rule("note_add", r"(?:اضف|اضيف|اضافه|سجل|احفظ|دون|add|save|take|new|create)\s+(?:لي\s+|me\s+)?(?:ال)?(?:ملاحظه|note)\s*(?:جديده|new)?\s*[:：\-–]?\s*(.+?)")
def _na(m):
    body = _clean(m.group(1))
    if not body:
        return None
    title = body if len(body) <= 40 else body[:40].rsplit(" ", 1)[0] or body[:40]
    return [("note_add", {"title": title, "body": body})], "note_add", {}


@rule("note_list", r"(?:(?:اعرض|اظهر|ورني|show|list)\s+(?:لي\s+|me\s+)?(?:ال)?(?:ملاحظاتي|ملاحظات|notes|my notes)|ملاحظاتي)")
def _nl(m):
    return [("note_list", {})], "note_list", {}


@rule("note_search", r"(?:ابحث|دور|search)\s+(?:في\s+|in\s+)?(?:ال)?(?:ملاحظات|notes)\s+(?:عن|for)?\s*(.+?)")
def _ns(m):
    q = _clean(m.group(1))
    return [("note_search", {"query": q})], "note_search", {}


@rule("remember", r"(?:تذكر|اذكر|remember)\s+(?:ان|أن|that)?\s*(.+?)")
def _rem(m):
    f = _clean(m.group(1))
    return ([("remember", {"fact": f})], "remember", {}) if f else None


@rule("recall", r"(?:ماذا|ماذا|شو|ايش)\s+(?:تتذكر|تعرف عني)(?:\s+عني)?|ما الذي تتذكره|(?:اعرض|اظهر|show)\s+(?:لي\s+)?(?:ما تتذكره|الذاكره|memory)|what do you (?:remember|know about me)")
def _rec(m):
    return [("recall", {})], "recall", {}


@rule("sysinfo", r"(?:معلومات\s+(?:ال)?(?:نظام|جهاز)|تشخيص|system info(?:rmation)?|diagnostics?|diag)")
def _si(m):
    return [("diag_report", {})], "sysinfo", {}


@rule("disk", r"(?:(?:مساحه|مساحة)\s+(?:ال)?(?:قرص|تخزين|disk)|(?:كم\s+)?(?:بقي|المتبقي)\s+(?:من\s+)?(?:ال)?(?:مساحه|قرص)|disk\s+(?:space|usage)|free space|storage)")
def _dk(m):
    return [("disk_usage", {})], "disk", {}


@rule("procs", r"(?:(?:اعرض|اظهر|show|list)\s+(?:لي\s+)?(?:ال)?(?:عمليات|برامج|processes|programs)|process list|top processes)")
def _pr(m):
    return [("process_list", {})], "procs", {}


@rule("clip", r"(?:اقرا|اعرض|read|show|paste)\s+(?:ال)?(?:حافظه|clipboard)|(?:ما في|محتوى)\s+(?:ال)?حافظه")
def _cl(m):
    return [("clipboard_read", {})], "clip", {}


@rule("convert", r"(?:حول|convert)\s+([0-9]+(?:\.[0-9]+)?)\s*(\S+)\s+(?:الى|to|in|into)\s+(\S+)")
def _cv(m):
    a, b = _UN.get(booster.norm(m.group(2))), _UN.get(booster.norm(m.group(3)))
    if not a or not b:
        return None
    return [("unit_convert", {"value": float(m.group(1)), "from_unit": a, "to_unit": b})], "convert", {"v": m.group(1), "a": m.group(2), "b": m.group(3)}


@rule("todo_add", r"(?:اضف|اضيف|سجل|add|new|create)\s+(?:لي\s+|me\s+)?(?:ال)?(?:مهمه|task|todo)\s*(?:جديده|new)?\s*[:：\-–]?\s*(.+?)")
def _ta(m):
    t = _clean(m.group(1))
    return ([("todo_add", {"text": t})], "todo_add", {}) if t else None


@rule("todo_list", r"(?:(?:اعرض|اظهر|ورني|show|list)\s+(?:لي\s+|me\s+)?(?:ال)?(?:مهامي|مهام|tasks|todos|my tasks)|مهامي)")
def _tl(m):
    return [("todo_list", {})], "todo_list", {}


_CALC_PRE = re.compile(PRE + _a(r"(?:احسب|كم يساوي|كم ناتج|كم حاصل|ما ناتج|ما حاصل|حاصل|calc(?:ulate)?|compute|what(?:'s| is)|كم)?\s*"), re.I)


def _calc(text):
    t = text.translate(_DIG).strip()
    m = _CALC_PRE.match(t)
    verb = bool(m and m.end() > 0 and re.search(r"[^\s]", t[:m.end()].replace("سند", "")))
    e = t[m.end():] if m else t
    e = re.sub(r"[=؟?!.]+\s*$", "", e).strip()
    e = e.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
    e = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", "*", e)
    for p, r_ in WORDS_OP:
        e = re.sub(p, f" {r_} ", e)
    e = re.sub(r"\s+", " ", e).strip()
    if not e or not _EXPR.match(e.replace("**", "*")) or not re.search(r"\d", e):
        return None
    if not re.search(r"[+\-*/%]", e):
        return None
    if re.search(r"\d\s+\d", e):
        return None
    return e


TEXT = {
    "greet": ("أهلاً بك! أنا سند. كيف أساعدك؟", "Hello! I'm Sanad. How can I help?"),
    "thanks": ("العفو! أنا في الخدمة.", "You're welcome! Happy to help."),
    "who": ("أنا «سند»، مساعد ذكي خفيف يعمل على جهازك ويتكلم العربية. أنفّذ مهام مثل الملفات والملاحظات والحساب والتذكير، وبياناتك تبقى عندك.",
            "I'm Sanad, a light assistant that runs on your own device. I handle files, notes, math and reminders, and your data stays with you."),
    "help": ("أستطيع: قراءة الملفات وكتابتها، حفظ الملاحظات والمهام، تذكّر المعلومات، الحساب وتحويل الوحدات، الوقت والتاريخ، معلومات النظام، والبحث على الويب. جرّب: «احسب 12*7» أو «أضف ملاحظة: ...».",
             "I can read and write files, save notes and tasks, remember facts, do math and unit conversion, tell the time, show system info and search the web. Try: \"calc 12*7\" or \"add note: ...\"."),
    "how": ("بخير والحمد لله، شكراً لسؤالك. كيف أساعدك؟", "I'm well, thanks for asking. How can I help?"),
    "time": ("الآن: {out}", "Now: {out}"),
    "calc": ("{expr} = {out}", "{expr} = {out}"),
    "fs_list": ("ملفات البيئة:\n{out}", "Files in this environment:\n{out}"),
    "fs_read": ("محتوى «{path}»:\n{out}", "Contents of \"{path}\":\n{out}"),
    "note_add": ("تم حفظ الملاحظة.", "Note saved."),
    "note_dup": ("هذه الملاحظة محفوظة من قبل.", "That note is already saved."),
    "note_list": ("ملاحظاتك:\n{out}", "Your notes:\n{out}"),
    "note_search": ("نتائج البحث في الملاحظات:\n{out}", "Notes found:\n{out}"),
    "remember": ("حسناً، سأتذكر ذلك.", "Okay, I'll remember that."),
    "recall": ("ما أتذكره عنك:\n{out}", "What I remember:\n{out}"),
    "sysinfo": ("معلومات النظام:\n{out}", "System info:\n{out}"),
    "disk": ("مساحة القرص: {out}", "Disk space: {out}"),
    "procs": ("أكثر البرامج استهلاكاً للذاكرة:\n{out}", "Top programs by memory:\n{out}"),
    "clip": ("نص الحافظة:\n{out}", "Clipboard text:\n{out}"),
    "convert": ("{v} {a} = {out}", "{v} {a} = {out}"),
    "todo_add": ("تمت إضافة المهمة.", "Task added."),
    "todo_list": ("مهامك:\n{out}", "Your tasks:\n{out}"),
    "err": ("تعذّر التنفيذ: {out}", "Could not do it: {out}"),
}


def match(text):
    """Returns (steps, key, fmt) or None. steps = [(tool, args)]."""
    t = (text or "").translate(_DIG)
    if not t.strip() or len(t) > 400:
        return None
    e = _calc(t)
    if e:
        return [("calc", {"expression": e})], "calc", {"expr": e}
    for name, rx, fn in R:
        m = rx.match(t)
        if m:
            r = fn(m)
            if r:
                return r
    return None


def try_fast(agent, text, asker, emit, st):
    """Answer from rules. Returns (answer, info) or None when no rule matches."""
    t0 = time.perf_counter()
    mt = match(text)
    if not mt:
        return None
    steps, key, fmt = mt
    enabled = st.get("enabled_tools") or None
    if any((enabled and n not in enabled) or n not in registry.TOOLS for n, _ in steps):
        return None
    lang = "ar" if _AR.search(text) else "en"
    idx = 0 if lang == "ar" else 1
    ctx = registry.Context(agent.env, agent.lang)
    out = ""
    info = {"risky": False, "tools": [], "fast": key}
    for name, args in steps:
        tl = registry.TOOLS[name]
        emit("tool", {"name": name, "args": args})
        info["tools"].append(name)
        if not permissions.decide(st, tl, args, asker):
            out = None
            emit("result", {"name": name, "result": i18n.t(agent.lang, "denied")})
            if st.pop("_dirty", False):
                agent.env.save_settings(st)
            answer = i18n.t(agent.lang, "denied")
            return answer, info
        cached = booster.tool_cache_get(name, args)
        out = cached if cached is not None else registry.run(name, ctx, args)
        if cached is None and not out.startswith("error"):
            booster.tool_cache_put(name, args, out)
        if tl["risk"] in ("write", "exec"):
            info["risky"] = True
        if st.pop("_dirty", False):
            agent.env.save_settings(st)
        emit("result", {"name": name, "result": out[:500]})
    out = (out or "").strip()
    if out.startswith("error"):
        if key == "note_add":
            ans = ("لم أحفظ الملاحظة: نصها فارغ أو غير مفيد." if lang == "ar" else "Note not saved: it is empty or a placeholder.")
        else:
            ans = TEXT["err"][idx].format(out=out[:300])
    else:
        if key == "note_add" and "already exists" in out:
            key = "note_dup"
        if key == "time" and lang == "ar":
            for en, ar in AR_DAYS.items():
                out = out.replace(en, ar)
        if key in ("fs_list", "note_list", "recall", "todo_list", "note_search") and out in ("", "(empty)", "no notes", "(no tasks)") or not out:
            out = "(لا شيء)" if lang == "ar" else "(nothing)"
        out = out[:1500]
        ans = TEXT[key][idx].format(out=out, **{k: v for k, v in fmt.items() if k != "out"})
    agent.last_fast = {"rule": key, "ms": round((time.perf_counter() - t0) * 1000, 2)}
    return ans, info


def try_chitchat(text, lang_ui="ar"):
    return None


# ---- sentence per tool: the final answer after a tool ran, built without the model ----
TOOL_TPL = {
    "fs_write": ("تم حفظ الملف «{path}».", "Saved the file \"{path}\"."),
    "fs_append": ("تمت الإضافة إلى الملف «{path}».", "Appended to \"{path}\"."),
    "fs_delete": ("تم حذف الملف «{path}».", "Deleted \"{path}\"."),
    "fs_mkdir": ("تم إنشاء المجلد «{path}».", "Created the folder \"{path}\"."),
    "fs_copy": ("تم نسخ «{src}» إلى «{dst}».", "Copied \"{src}\" to \"{dst}\"."),
    "fs_move": ("تم نقل «{src}» إلى «{dst}».", "Moved \"{src}\" to \"{dst}\"."),
    "note_add": ("تم حفظ الملاحظة.", "Note saved."),
    "remember": ("حسناً، سأتذكر ذلك.", "Okay, I'll remember that."),
    "todo_add": ("تمت إضافة المهمة.", "Task added."),
    "todo_done": ("تم إنجاز المهمة.", "Task marked done."),
    "calc": ("الناتج: {out}", "Result: {out}"),
    "now": ("الآن: {out}", "Now: {out}"),
    "unit_convert": ("النتيجة: {out}", "Result: {out}"),
    "date_diff": ("الفرق: {out} يوماً.", "Difference: {out} days."),
    "date_add": ("التاريخ الجديد: {out}", "New date: {out}"),
    "note_list": ("ملاحظاتك:\n{out}", "Your notes:\n{out}"),
    "todo_list": ("مهامك:\n{out}", "Your tasks:\n{out}"),
    "recall": ("ما أتذكره عنك:\n{out}", "What I remember:\n{out}"),
    "fs_list": ("ملفات البيئة:\n{out}", "Files:\n{out}"),
    "disk_usage": ("مساحة القرص: {out}", "Disk space: {out}"),
}


class _D(dict):
    def __missing__(self, k):
        return ""


def tool_sentence(name, args, out, text):
    """Final sentence for a finished tool call, in the language of the user's text. None = let the model answer."""
    t = TOOL_TPL.get(name)
    if not t:
        return None
    ar = bool(_AR.search(text or ""))
    out = (out or "").strip()
    if out.startswith("error"):
        return TEXT["err"][0 if ar else 1].format(out=out[:300])
    if name == "note_add" and "already exists" in out:
        return TEXT["note_dup"][0 if ar else 1]
    if name == "now" and ar:
        for en, a in AR_DAYS.items():
            out = out.replace(en, a)
    if name == "date_diff":
        out = out.split()[0] if out else out
    return t[0 if ar else 1].format_map(_D(out=out[:1500], **{k: str(v) for k, v in (args or {}).items()}))
