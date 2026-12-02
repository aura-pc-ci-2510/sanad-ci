"""Plugin interface for tools.

A tool plugin is any .py file in sanad/tools (or in <SANAD_HOME>/plugins) that uses
@tool(...) from this module. Nothing else to register.

    from sanad.core.registry import tool

    @tool("hello", "Say hello", risk="read",
          params={"name": {"type": "string", "description": "who"}}, required=["name"])
    def hello(ctx, name):
        return f"hello {name}"

`ctx` gives the tool its environment: ctx.env (Env), ctx.path(rel) (safe path
inside the environment's files folder), ctx.lang.
Risk classes: read, write, exec, net. The permission policy works on these.
"""
import importlib
import importlib.util
import pkgutil
from pathlib import Path

TOOLS: dict = {}


def tool(name, description, risk="read", params=None, required=None):
    def deco(fn):
        TOOLS[name] = {
            "name": name, "description": description, "risk": risk, "fn": fn,
            "schema": {"type": "object", "properties": params or {}, "required": required or []},
        }
        return fn
    return deco


class Context:
    def __init__(self, env, lang="ar"):
        self.env = env
        self.lang = lang

    def path(self, rel: str) -> Path:
        base = self.env.files.resolve()
        p = (base / (rel or ".")).resolve()
        if p != base and base not in p.parents:
            raise PermissionError("path is outside the environment folder")
        return p


def load_plugins(extra_dir: Path | None = None):
    from .. import tools as pkg
    for m in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{pkg.__name__}.{m.name}")
    if extra_dir and extra_dir.exists():
        for f in sorted(extra_dir.glob("*.py")):
            spec = importlib.util.spec_from_file_location(f"sanad_plugin_{f.stem}", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
    return TOOLS


def specs(enabled=None):
    """OpenAI-style function specs."""
    out = []
    for t in TOOLS.values():
        if enabled and t["name"] not in enabled:
            continue
        out.append({"type": "function", "function": {
            "name": t["name"], "description": t["description"], "parameters": t["schema"]}})
    return out


def run(name, ctx, args):
    t = TOOLS.get(name)
    if not t:
        return f"error: unknown tool {name}"
    try:
        return str(t["fn"](ctx, **(args or {})))[:12000]
    except TypeError as e:
        return f"error: bad arguments ({e})"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"
