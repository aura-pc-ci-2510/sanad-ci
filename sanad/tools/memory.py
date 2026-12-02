"""Notes and memory in the environment's SQLite file."""
from ..core.registry import tool


@tool("note_add", "Save a note", "write",
      {"title": {"type": "string"}, "body": {"type": "string"}}, ["title", "body"])
def note_add(ctx, title, body):
    from ..core import booster
    if booster.junk_note(title, body):
        return "error: empty or placeholder note, not saved"
    with ctx.env.db() as c:
        dup = c.execute("SELECT id FROM notes WHERE lower(trim(title))=lower(trim(?)) AND lower(trim(body))=lower(trim(?))", (title, body)).fetchone()
        if dup:
            return f"note {dup['id']} already exists, not saved again"
        cur = c.execute("INSERT INTO notes(title,body) VALUES(?,?)", (title, body))
        return f"note {cur.lastrowid} saved"


@tool("note_list", "List recent notes", "read")
def note_list(ctx):
    with ctx.env.db() as c:
        rows = c.execute("SELECT id,title,created FROM notes ORDER BY id DESC LIMIT 30").fetchall()
    return "\n".join(f"{r['id']}: {r['title']} ({r['created']})" for r in rows) or "no notes"


@tool("note_search", "Search notes by words", "read", {"query": {"type": "string"}}, ["query"])
def note_search(ctx, query):
    q = f"%{query}%"
    with ctx.env.db() as c:
        rows = c.execute("SELECT id,title,body FROM notes WHERE title LIKE ? OR body LIKE ? LIMIT 10", (q, q)).fetchall()
    return "\n".join(f"{r['id']}: {r['title']}\n{r['body'][:300]}" for r in rows) or "nothing found"


@tool("note_delete", "Delete a note by id", "write", {"id": {"type": "integer"}}, ["id"])
def note_delete(ctx, id):
    with ctx.env.db() as c:
        c.execute("DELETE FROM notes WHERE id=?", (int(id),))
    return "deleted"


@tool("remember", "Remember a short fact about the user for later chats in this environment", "write",
      {"fact": {"type": "string"}}, ["fact"])
def remember(ctx, fact):
    with ctx.env.db() as c:
        c.execute("INSERT OR IGNORE INTO memory(fact) VALUES(?)", (fact.strip(),))
    return "remembered"


@tool("recall", "List remembered facts", "read")
def recall(ctx):
    with ctx.env.db() as c:
        rows = c.execute("SELECT id,fact FROM memory ORDER BY id").fetchall()
    return "\n".join(f"{r['id']}: {r['fact']}" for r in rows) or "nothing remembered"


@tool("forget", "Forget a remembered fact by id", "write", {"id": {"type": "integer"}}, ["id"])
def forget(ctx, id):
    with ctx.env.db() as c:
        c.execute("DELETE FROM memory WHERE id=?", (int(id),))
    return "forgotten"
