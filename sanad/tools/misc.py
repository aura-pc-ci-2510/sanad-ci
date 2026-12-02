import ast
import csv
import datetime
import operator
import re
import sqlite3
from ..core.registry import tool

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.FloorDiv: operator.floordiv}


def _ev(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        return OPS[type(n.op)](_ev(n.left), _ev(n.right))
    if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
        return OPS[type(n.op)](_ev(n.operand))
    raise ValueError("unsupported expression")


@tool("calc", "Evaluate an arithmetic expression", "read", {"expression": {"type": "string"}}, ["expression"])
def calc(ctx, expression):
    return str(_ev(ast.parse(expression, mode="eval").body))


@tool("now", "Current date and time", "read")
def now(ctx):
    return datetime.datetime.now().strftime("%A %Y-%m-%d %H:%M:%S")


@tool("csv_read", "Read the first rows of a CSV file", "read",
      {"path": {"type": "string"}, "rows": {"type": "integer"}}, ["path"])
def csv_read(ctx, path, rows=20):
    with ctx.path(path).open(encoding="utf-8", newline="") as f:
        out = [" | ".join(r) for _, r in zip(range(int(rows) + 1), csv.reader(f))]
    return "\n".join(out)


@tool("kb_search", "Search this environment's text/markdown files by words, with file and line", "read",
      {"query": {"type": "string"}}, ["query"])
def kb_search(ctx, query):
    """Tiny knowledge base: SQLite FTS5 index built on the fly over the files folder."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE k USING fts5(path, line, text, tokenize='unicode61 remove_diacritics 2')")
    for p in ctx.env.files.rglob("*"):
        if p.suffix.lower() in (".md", ".txt") and p.is_file():
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if line.strip():
                    db.execute("INSERT INTO k VALUES(?,?,?)", (str(p.relative_to(ctx.env.files)), i, line))
    words = " OR ".join(f'"{w}"' for w in re.findall(r"\w+", query))
    if not words:
        return "empty query"
    rows = db.execute("SELECT path,line,text FROM k WHERE k MATCH ? ORDER BY rank LIMIT 6", (words,)).fetchall()
    return "\n".join(f"{p}:{l}: {t[:200]}" for p, l, t in rows) or "nothing found"


@tool("env_info", "Describe the current environment", "read")
def env_info(ctx):
    s = ctx.env.settings()
    return f"environment={ctx.env.name} folder={ctx.env.files} policy={s['policy']}"
