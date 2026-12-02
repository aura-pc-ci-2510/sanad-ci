# Merging into Aura

Layers (each only imports the one below):
1. `sanad/tools/*` plain functions registered with `@tool`. Take a `ctx` (environment). No HTTP, no UI.
2. `sanad/core/*` agent loop, provider client, permissions, environments, scheduler, i18n. No HTTP.
3. `sanad/server.py` + `sanad/web/` thin HTTP and UI. Replace with Aura's own screens.

Host app contract:
- `Agent(env_name, lang).ask(text, asker=callback, on_event=callback)`; `asker(tool, args)` returns `once|always|deny`
  so Aura can show its own permission sheet.
- Storage root is `SANAD_HOME`; point it to Aura's app-data folder. Environments map to Aura workspaces.
- Strings: `sanad/i18n/*.json`, flat key/value, easy to import into Aura's i18n.
- If Aura is not Python: the HTTP API in server.py is the whole contract (state, chat, approve, env, config),
  or port layer 2 (about 400 lines); tools are one function each.
