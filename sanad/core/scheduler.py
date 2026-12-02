"""Scheduled tasks stored per environment. Runs headless: only 'allow' tools work."""
import threading
import time
from . import envs
from .agent import Agent


def due_run(env_name: str, now=None):
    """Run every due schedule of one environment once. Returns the count."""
    now = now or time.time()
    env = envs.Env(env_name)
    n = 0
    with env.db() as c:
        rows = c.execute("SELECT * FROM schedules WHERE active=1 AND next_run<=?", (now,)).fetchall()
    for r in rows:
        try:
            res = Agent(env_name).ask(r["prompt"], asker=None, save=False)
        except Exception as e:
            res = f"error: {e}"
        with env.db() as c:
            c.execute("INSERT INTO runs(schedule_id,result) VALUES(?,?)", (r["id"], res))
            c.execute("UPDATE schedules SET next_run=? WHERE id=?", (now + r["every_min"] * 60, r["id"]))
        n += 1
    return n


def start(interval=20):
    def loop():
        while True:
            for name in envs.list_envs():
                try:
                    due_run(name)
                except Exception:
                    pass
            time.sleep(interval)
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t
