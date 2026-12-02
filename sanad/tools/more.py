"""Extra local tools: text, data, dates, files, archives, hashes, tasks, system. Standard library only."""
import base64
import calendar
import datetime
import difflib
import hashlib
import json
import random
import re
import shutil
import statistics
import subprocess
import sys
import urllib.parse
import urllib.request
import uuid
import zipfile
from ..core.registry import tool

S = {"type": "string"}
I = {"type": "integer"}


def _p(ctx, rel):
    return ctx.path(rel)


# ---------- text ----------
@tool("text_stats", "Count characters, words and lines in a text", "read", {"text": S}, ["text"])
def text_stats(ctx, text):
    return f"chars={len(text)} words={len(text.split())} lines={len(text.splitlines()) or 1}"


@tool("regex_find", "Find all regex matches in a text", "read", {"pattern": S, "text": S}, ["pattern", "text"])
def regex_find(ctx, pattern, text):
    r = re.findall(pattern, text)[:100]
    return json.dumps(r, ensure_ascii=False)


@tool("text_diff", "Show a unified diff of two texts", "read", {"a": S, "b": S}, ["a", "b"])
def text_diff(ctx, a, b):
    return "\n".join(difflib.unified_diff(a.splitlines(), b.splitlines(), "a", "b", lineterm="")) or "identical"


@tool("json_pretty", "Validate and pretty-print JSON text", "read", {"text": S}, ["text"])
def json_pretty(ctx, text):
    return json.dumps(json.loads(text), ensure_ascii=False, indent=2)


@tool("base64_tool", "Base64 encode or decode text", "read", {"text": S, "mode": {"type": "string", "enum": ["encode", "decode"]}}, ["text", "mode"])
def base64_tool(ctx, text, mode):
    if mode == "decode":
        return base64.b64decode(text).decode("utf-8", "replace")
    return base64.b64encode(text.encode()).decode()


@tool("url_codec", "URL encode or decode text", "read", {"text": S, "mode": {"type": "string", "enum": ["encode", "decode"]}}, ["text", "mode"])
def url_codec(ctx, text, mode):
    return urllib.parse.unquote(text) if mode == "decode" else urllib.parse.quote(text)


@tool("hash_text", "Hash a text (md5, sha1, sha256)", "read", {"text": S, "algo": S}, ["text"])
def hash_text(ctx, text, algo="sha256"):
    if algo not in ("md5", "sha1", "sha256", "sha512"):
        raise ValueError("algo must be md5, sha1, sha256 or sha512")
    return hashlib.new(algo, text.encode()).hexdigest()


# ---------- math / convert ----------
_UNITS = {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "in": 0.0254, "ft": 0.3048, "mi": 1609.344,
          "g": 0.001, "kg": 1, "lb": 0.45359237, "oz": 0.028349523,
          "b": 1, "kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3, "tb": 1024 ** 4,
          "s": 1, "min": 60, "h": 3600, "day": 86400}


@tool("unit_convert", "Convert between units (length, mass, data size, time, temperature c/f/k)", "read",
      {"value": {"type": "number"}, "from_unit": S, "to_unit": S}, ["value", "from_unit", "to_unit"])
def unit_convert(ctx, value, from_unit, to_unit):
    a, b = from_unit.lower(), to_unit.lower()
    v = float(value)
    if a in ("c", "f", "k") and b in ("c", "f", "k"):
        c = v if a == "c" else (v - 32) * 5 / 9 if a == "f" else v - 273.15
        return f"{round(c if b == 'c' else c * 9 / 5 + 32 if b == 'f' else c + 273.15, 4)} {b}"
    if a not in _UNITS or b not in _UNITS:
        raise ValueError("unknown unit")
    return f"{round(v * _UNITS[a] / _UNITS[b], 6)} {b}"


@tool("stats_basic", "Mean, median, min, max and sum of a list of numbers", "read", {"numbers": {"type": "array", "items": {"type": "number"}}}, ["numbers"])
def stats_basic(ctx, numbers):
    n = [float(x) for x in numbers]
    return f"count={len(n)} sum={sum(n)} mean={statistics.mean(n):.4g} median={statistics.median(n):.4g} min={min(n)} max={max(n)}"


@tool("random_gen", "Random number in a range, a random pick from a list, or a UUID", "read",
      {"kind": {"type": "string", "enum": ["number", "pick", "uuid"]}, "low": I, "high": I, "items": {"type": "array", "items": S}}, ["kind"])
def random_gen(ctx, kind, low=1, high=100, items=None):
    if kind == "uuid":
        return str(uuid.uuid4())
    if kind == "pick":
        return random.choice(items or ["-"])
    return str(random.randint(int(low), int(high)))


# ---------- dates ----------
def _d(s):
    return datetime.date.fromisoformat(s)


@tool("date_diff", "Days between two dates (YYYY-MM-DD)", "read", {"start": S, "end": S}, ["start", "end"])
def date_diff(ctx, start, end):
    d = (_d(end) - _d(start)).days
    return f"{d} days ({d // 7} weeks and {d % 7} days)"


@tool("date_add", "Add days to a date (YYYY-MM-DD); negative subtracts", "read", {"date": S, "days": I}, ["date", "days"])
def date_add(ctx, date, days):
    r = _d(date) + datetime.timedelta(days=int(days))
    return r.strftime("%A %Y-%m-%d")


@tool("calendar_month", "Text calendar of a month", "read", {"year": I, "month": I}, ["year", "month"])
def calendar_month(ctx, year, month):
    return calendar.TextCalendar(calendar.SATURDAY).formatmonth(int(year), int(month))


# ---------- files ----------
@tool("fs_mkdir", "Create a folder inside the environment", "write", {"path": S}, ["path"])
def fs_mkdir(ctx, path):
    _p(ctx, path).mkdir(parents=True, exist_ok=True)
    return "created " + path


@tool("fs_copy", "Copy a file inside the environment", "write", {"src": S, "dst": S}, ["src", "dst"])
def fs_copy(ctx, src, dst):
    d = _p(ctx, dst)
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(_p(ctx, src), d)
    return f"copied {src} -> {dst}"


@tool("fs_move", "Move or rename a file inside the environment", "write", {"src": S, "dst": S}, ["src", "dst"])
def fs_move(ctx, src, dst):
    d = _p(ctx, dst)
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(_p(ctx, src)), str(d))
    return f"moved {src} -> {dst}"


@tool("fs_info", "Size and modified time of a file or folder", "read", {"path": S}, ["path"])
def fs_info(ctx, path):
    p = _p(ctx, path)
    st = p.stat()
    size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else st.st_size
    return f"{'folder' if p.is_dir() else 'file'} size={size} bytes modified={datetime.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}"


@tool("fs_tree", "Folder tree (max 200 entries)", "read", {"path": S}, [])
def fs_tree(ctx, path="."):
    base = _p(ctx, path)
    out = []
    for f in sorted(base.rglob("*"))[:200]:
        out.append("  " * (len(f.relative_to(base).parts) - 1) + f.name + ("/" if f.is_dir() else ""))
    return "\n".join(out) or "(empty)"


@tool("hash_file", "Hash a file (md5, sha1, sha256)", "read", {"path": S, "algo": S}, ["path"])
def hash_file(ctx, path, algo="sha256"):
    if algo not in ("md5", "sha1", "sha256", "sha512"):
        raise ValueError("algo must be md5, sha1, sha256 or sha512")
    h = hashlib.new(algo)
    with _p(ctx, path).open("rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


@tool("zip_create", "Zip files or a folder into an archive", "write", {"path": S, "archive": S}, ["path", "archive"])
def zip_create(ctx, path, archive):
    src, dst = _p(ctx, path), _p(ctx, archive)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for f in ([src] if src.is_file() else [x for x in src.rglob("*") if x.is_file() and x != dst]):
            z.write(f, f.relative_to(src.parent))
    return f"{archive}: {dst.stat().st_size} bytes"


@tool("zip_list", "List the files inside a zip archive", "read", {"archive": S}, ["archive"])
def zip_list(ctx, archive):
    with zipfile.ZipFile(_p(ctx, archive)) as z:
        return "\n".join(f"{i.file_size:>10}  {i.filename}" for i in z.infolist()[:200])


@tool("zip_extract", "Extract a zip archive into a folder of the environment", "write", {"archive": S, "folder": S}, ["archive", "folder"])
def zip_extract(ctx, archive, folder):
    dst = _p(ctx, folder)
    with zipfile.ZipFile(_p(ctx, archive)) as z:
        for i in z.infolist():   # refuse paths that escape the folder
            t = (dst / i.filename).resolve()
            if dst.resolve() not in t.parents and t != dst.resolve():
                raise PermissionError("unsafe path in archive")
        z.extractall(dst)
    return f"extracted to {folder}"


# ---------- data ----------
@tool("json_query", "Read a value from a JSON file by dotted path, e.g. users.0.name", "read", {"path": S, "query": S}, ["path", "query"])
def json_query(ctx, path, query=""):
    v = json.loads(_p(ctx, path).read_text(encoding="utf-8"))
    for k in [x for x in query.split(".") if x]:
        v = v[int(k)] if isinstance(v, list) else v[k]
    return json.dumps(v, ensure_ascii=False)[:3000]


@tool("csv_stats", "Summary (count, min, max, mean) of one numeric CSV column", "read", {"path": S, "column": S}, ["path", "column"])
def csv_stats(ctx, path, column):
    import csv
    vals = []
    with _p(ctx, path).open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            try:
                vals.append(float(r[column]))
            except (KeyError, ValueError):
                pass
    if not vals:
        return "no numeric values"
    return f"count={len(vals)} min={min(vals)} max={max(vals)} mean={statistics.mean(vals):.4g} sum={sum(vals)}"


# ---------- system ----------
@tool("disk_usage", "Free and total disk space", "read", {}, [])
def disk_usage(ctx):
    u = shutil.disk_usage(str(ctx.env.files))
    return f"total={u.total >> 20} MB used={u.used >> 20} MB free={u.free >> 20} MB"


def _clip_cmds():
    if sys.platform.startswith("win"):
        return ["powershell", "-NoProfile", "-Command", "Get-Clipboard"], ["clip"]
    if sys.platform == "darwin":
        return ["pbpaste"], ["pbcopy"]
    return ["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard"]


@tool("clipboard_read", "Read the text on the clipboard", "exec", {}, [])
def clipboard_read(ctx):
    r = subprocess.run(_clip_cmds()[0], capture_output=True, timeout=10)
    return r.stdout.decode("utf-8", "replace")[:3000]


@tool("clipboard_write", "Put text on the clipboard", "exec", {"text": S}, ["text"])
def clipboard_write(ctx, text):
    subprocess.run(_clip_cmds()[1], input=text.encode("utf-16-le" if sys.platform.startswith("win") else "utf-8"), timeout=10, check=True)
    return "copied"


# ---------- tasks ----------
def _todo_db(ctx):
    c = ctx.env.db()
    c.execute("CREATE TABLE IF NOT EXISTS todos(id INTEGER PRIMARY KEY, text TEXT, due TEXT, done INTEGER DEFAULT 0)")
    return c


@tool("todo_add", "Add a task to the to-do list", "write", {"text": S, "due": S}, ["text"])
def todo_add(ctx, text, due=""):
    with _todo_db(ctx) as c:
        n = c.execute("INSERT INTO todos(text,due) VALUES(?,?)", (text, due)).lastrowid
    return f"task {n} added"


@tool("todo_list", "List open tasks", "read", {"all": {"type": "boolean"}}, [])
def todo_list(ctx, all=False):
    with _todo_db(ctx) as c:
        rows = c.execute("SELECT * FROM todos" + ("" if all else " WHERE done=0") + " ORDER BY id").fetchall()
    return "\n".join(f"{r['id']}. [{'x' if r['done'] else ' '}] {r['text']} {r['due'] or ''}".strip() for r in rows) or "(no tasks)"


@tool("todo_done", "Mark a task as done", "write", {"id": I}, ["id"])
def todo_done(ctx, id):
    with _todo_db(ctx) as c:
        c.execute("UPDATE todos SET done=1 WHERE id=?", (int(id),))
    return f"task {id} done"


# ---------- web ----------
@tool("http_head", "HTTP status and headers of a URL", "net", {"url": S}, ["url"])
def http_head(ctx, url):
    if not url.startswith(("http://", "https://")):
        raise ValueError("http(s) only")
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Sanad"})
    with urllib.request.urlopen(req, timeout=15) as r:
        h = {k: v for k, v in r.headers.items() if k.lower() in ("content-type", "content-length", "last-modified", "server")}
        return f"{r.status} {json.dumps(h)}"


@tool("web_download", "Download a file from a URL into the environment (max 25 MB)", "net", {"url": S, "path": S}, ["url", "path"])
def web_download(ctx, url, path):
    if not url.startswith(("http://", "https://")):
        raise ValueError("http(s) only")
    dst = _p(ctx, path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Sanad"}), timeout=30) as r, dst.open("wb") as f:
        for ch in iter(lambda: r.read(1 << 16), b""):
            n += len(ch)
            if n > 25 << 20:
                f.close(); dst.unlink(); raise ValueError("file too large")
            f.write(ch)
    return f"saved {path} ({n} bytes)"


# ---------- more system tools ----------
@tool("process_list", "List running programs (name and memory), top 25 by memory", "read", {}, [])
def process_list(ctx):
    if sys.platform.startswith("win"):
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=20)
        import csv, io
        rows = list(csv.reader(io.StringIO(r.stdout.decode("cp1252", "replace"))))
        def mem(x):
            return int(re.sub(r"\D", "", x[4]) or 0)
        rows.sort(key=mem, reverse=True)
        return "\n".join(f"{x[0]}  {x[4]}" for x in rows[:25])
    r = subprocess.run(["ps", "-eo", "rss,comm", "--sort=-rss"], capture_output=True, timeout=20)
    return "\n".join(r.stdout.decode("utf-8", "replace").splitlines()[1:26])


@tool("notify", "Show a desktop notification", "exec", {"title": S, "message": S}, ["title", "message"])
def notify(ctx, title, message):
    if sys.platform.startswith("win"):
        t, m = title.replace("'", " "), message.replace("'", " ")
        ps = ("[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime];"
              "$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent('ToastText02');"
              f"$x.GetElementsByTagName('text')[0].AppendChild($x.CreateTextNode('{t}'))|Out-Null;"
              f"$x.GetElementsByTagName('text')[1].AppendChild($x.CreateTextNode('{m}'))|Out-Null;"
              "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Sanad').Show([Windows.UI.Notifications.ToastNotification]::new($x))")
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=20)
    elif sys.platform == "darwin":
        subprocess.run(["osascript", "-e", f'display notification "{message}" with title "{title}"'], timeout=10)
    else:
        subprocess.run(["notify-send", title, message], timeout=10)
    return "notification sent"


@tool("csv_write", "Write rows to a CSV file (UTF-8 with BOM so Excel shows Arabic)", "write",
      {"path": S, "rows": {"type": "array", "items": {"type": "array", "items": S}}}, ["path", "rows"])
def csv_write(ctx, path, rows):
    import csv
    d = _p(ctx, path)
    d.parent.mkdir(parents=True, exist_ok=True)
    with d.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    return f"wrote {len(rows)} rows to {path}"


@tool("backup_create", "Zip this environment (files, notes, memory, no keys) into its files folder", "write", {}, [])
def backup_create(ctx):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = ctx.env.files / f"backup-{stamp}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in ctx.env.files.rglob("*"):
            if f.is_file() and f != out and not f.name.startswith("backup-"):
                z.write(f, "files/" + str(f.relative_to(ctx.env.files)))
        z.write(ctx.env.db_path, "memory.db")
        st = ctx.env.dir / "env.json"
        if st.exists():
            z.write(st, "env.json")
    return f"{out.name}: {out.stat().st_size} bytes"


@tool("diag_report", "Diagnostics summary (version, platform, tools, providers without keys)", "read", {}, [])
def diag_report(ctx):
    from .. import __version__
    from ..core import config, registry
    cfg = config.load()
    return json.dumps({"version": __version__, "python": sys.version.split()[0], "platform": sys.platform,
                       "tools": len(registry.TOOLS), "provider_chain": [c["name"] for c in cfg["chain"] if c.get("enabled", True)],
                       "has_key": {n: bool(config.provider(cfg, n)["api_key"]) for n in cfg["providers"]}}, ensure_ascii=False)
