import time
from ..core.registry import tool


@tool("schedule_add", "Schedule a prompt to run every N minutes in this environment", "write",
      {"prompt": {"type": "string"}, "every_minutes": {"type": "integer"}}, ["prompt", "every_minutes"])
def schedule_add(ctx, prompt, every_minutes):
    n = max(1, int(every_minutes))
    with ctx.env.db() as c:
        cur = c.execute("INSERT INTO schedules(prompt,every_min,next_run) VALUES(?,?,?)",
                        (prompt, n, time.time() + n * 60))
        return f"schedule {cur.lastrowid} every {n} min"


@tool("schedule_list", "List scheduled tasks and their latest result", "read")
def schedule_list(ctx):
    with ctx.env.db() as c:
        rows = c.execute("SELECT * FROM schedules").fetchall()
        out = []
        for r in rows:
            last = c.execute("SELECT result FROM runs WHERE schedule_id=? ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
            out.append(f"{r['id']}: every {r['every_min']} min: {r['prompt']} | last: {(last['result'][:120] if last else '-')}")
    return "\n".join(out) or "no schedules"


@tool("schedule_remove", "Remove a scheduled task", "write", {"id": {"type": "integer"}}, ["id"])
def schedule_remove(ctx, id):
    with ctx.env.db() as c:
        c.execute("DELETE FROM schedules WHERE id=?", (int(id),))
    return "removed"
