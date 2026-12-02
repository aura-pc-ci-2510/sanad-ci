"""Ask / allow / deny per risk class, plus 'always allow' per tool.

The UI (or any host app such as Aura) supplies `asker(tool, args) -> 'once'|'always'|'deny'`.
Non-interactive runs (scheduled tasks) pass asker=None: anything needing 'ask' is denied.
"""


def decide(env_settings: dict, tool: dict, args: dict, asker):
    name = tool["name"]
    tp = (env_settings.get("tool_policy") or {}).get(name)   # per-tool level set in Settings
    if tp == "deny":
        return False
    if tp == "allow":
        return True
    if tp != "ask" and name in env_settings.get("always_allow", []):
        return True
    mode = "ask" if tp == "ask" else env_settings["policy"].get(tool["risk"], "ask")
    if mode == "allow":
        return True
    if mode == "deny":
        return False
    if asker is None:
        return False
    answer = asker(tool, args)
    if answer == "always":
        env_settings.setdefault("always_allow", []).append(name)
        env_settings["_dirty"] = True
        return True
    return answer == "once"
