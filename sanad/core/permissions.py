"""Ask / allow / deny per risk class, plus 'always allow' per tool.

The UI (or any host app such as Aura) supplies `asker(tool, args) -> 'once'|'always'|'deny'`.
Non-interactive runs (scheduled tasks) pass asker=None: anything needing 'ask' is denied.
"""


def decide(env_settings: dict, tool: dict, args: dict, asker):
    name = tool["name"]
    if name in env_settings.get("always_allow", []):
        return True
    mode = env_settings["policy"].get(tool["risk"], "ask")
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
