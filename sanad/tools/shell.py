import subprocess
from ..core.registry import tool


@tool("shell_run", "Run a shell command inside the environment folder (asks permission)", "exec",
      {"command": {"type": "string"}, "timeout": {"type": "integer", "description": "seconds, max 60"}}, ["command"])
def shell_run(ctx, command, timeout=30):
    r = subprocess.run(command, shell=True, cwd=str(ctx.env.files), capture_output=True,
                       text=True, timeout=min(int(timeout), 60), errors="replace")
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
    return f"exit {r.returncode}\n{out[-6000:]}"
