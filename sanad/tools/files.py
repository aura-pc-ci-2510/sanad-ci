"""File tools. All paths are relative to the environment's files folder."""
import re
from ..core.registry import tool

P = {"path": {"type": "string", "description": "relative path"}}


@tool("fs_list", "List files in a folder of the environment", "read",
      {"path": {"type": "string", "description": "folder, default ."}})
def fs_list(ctx, path="."):
    d = ctx.path(path)
    rows = []
    for p in sorted(d.iterdir()):
        rows.append(("[d] " if p.is_dir() else "    ") + p.name + ("" if p.is_dir() else f" ({p.stat().st_size} B)"))
    return "\n".join(rows) or "(empty)"


@tool("fs_read", "Read a text file, in pages of 4000 characters", "read",
      {**P, "page": {"type": "integer", "description": "page number from 1"}}, ["path"])
def fs_read(ctx, path, page=1):
    text = ctx.path(path).read_text(encoding="utf-8", errors="replace")
    n = 4000
    page = max(1, int(page))
    chunk = text[(page - 1) * n: page * n]
    more = f"\n[page {page} of {max(1, -(-len(text) // n))}]"
    return chunk + more


@tool("fs_write", "Create or overwrite a text file", "write",
      {**P, "content": {"type": "string"}}, ["path", "content"])
def fs_write(ctx, path, content):
    p = ctx.path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"wrote {len(content)} chars to {path}"


@tool("fs_append", "Append text to a file", "write",
      {**P, "content": {"type": "string"}}, ["path", "content"])
def fs_append(ctx, path, content):
    p = ctx.path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(content)
    return "ok"


@tool("fs_delete", "Delete a file", "write", P, ["path"])
def fs_delete(ctx, path):
    p = ctx.path(path)
    if p.is_dir():
        raise IsADirectoryError("folders are not deleted by this tool")
    p.unlink()
    return "deleted"


@tool("fs_search", "Search text inside the environment's files (substring or regex)", "read",
      {"pattern": {"type": "string"}}, ["pattern"])
def fs_search(ctx, pattern):
    try:
        rx = re.compile(pattern, re.I)
    except re.error:
        rx = re.compile(re.escape(pattern), re.I)
    hits = []
    base = ctx.env.files
    for p in base.rglob("*"):
        if p.is_file() and p.stat().st_size < 2_000_000:
            try:
                for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{p.relative_to(base)}:{i}: {line[:160]}")
                        if len(hits) >= 40:
                            return "\n".join(hits)
            except Exception:
                continue
    return "\n".join(hits) or "no matches"
