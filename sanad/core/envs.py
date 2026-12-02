"""Environments: each has its own folder, settings and SQLite memory."""
import json
import shutil
import sqlite3
from . import paths, safeio

DEFAULT_SETTINGS = {
    "system_prompt": "",
    "provider": "",          # empty = use the global one
    "model": "",
    "policy": {"read": "allow", "write": "ask", "exec": "ask", "net": "allow"},
    "tool_policy": {},        # per tool: ask | allow | deny (empty = follow the risk policy)
    "always_allow": [],       # tool names approved with "always"
    "enabled_tools": [],      # empty = all
    "max_steps": 8,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, title TEXT, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, fact TEXT UNIQUE, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, role TEXT, content TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS schedules(id INTEGER PRIMARY KEY, prompt TEXT, every_min INTEGER, next_run REAL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, schedule_id INTEGER, started TEXT DEFAULT CURRENT_TIMESTAMP, result TEXT);
"""


class Env:
    def __init__(self, name: str):
        self.name = paths.safe_name(name)
        self.dir = paths.env_dir(self.name)
        self.files = self.dir / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.db_path = self.dir / "memory.db"
        self._init_db()

    def _init_db(self):
        with self.db() as c:
            c.executescript(SCHEMA)

    def db(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    # settings
    def settings(self) -> dict:
        s = json.loads(json.dumps(DEFAULT_SETTINGS))
        f = self.dir / "env.json"
        u = safeio.read_json(f)
        if isinstance(u, dict):
            pol = u.pop("policy", {})
            s.update(u)
            if isinstance(pol, dict):
                s["policy"].update(pol)
        return s

    def save_settings(self, s: dict):
        safeio.write_json(self.dir / "env.json", {k: v for k, v in s.items() if not k.startswith("_")})

    def merge_always(self, st: dict):
        """Persist 'always allow' choices without overwriting other settings changed meanwhile
        (a long turn waits for approval; the user may have edited Settings in the meantime)."""
        fresh = self.settings()
        fresh["always_allow"] = list(dict.fromkeys(list(fresh.get("always_allow", [])) + list(st.get("always_allow", []))))
        self.save_settings(fresh)

    # history
    def add_message(self, role: str, content: str):
        with self.db() as c:
            c.execute("INSERT INTO messages(role,content) VALUES(?,?)", (role, content))

    def history(self, limit=20):
        with self.db() as c:
            rows = c.execute("SELECT role,content FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_history(self):
        with self.db() as c:
            c.execute("DELETE FROM messages")


def list_envs():
    root = paths.home() / "envs"
    root.mkdir(exist_ok=True)
    return sorted(p.name for p in root.iterdir() if p.is_dir())


def create(name: str) -> Env:
    return Env(name)


def delete(name: str):
    d = paths.env_dir(name)
    if d.exists():
        shutil.rmtree(d)
