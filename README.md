# Sanad · سند

A light, Arabic-first agent. One Python process (standard library only, no pip install),
a small web UI, 26 tools, per-environment folders, settings and SQLite memory.
Written from scratch. Inspired by the idea of an Arabic desktop agent, no code taken from any project.

## Run
    python -m sanad            # then open http://127.0.0.1:8765
    python tests/test_core.py  # unit tests, no network

## Models (OpenAI-compatible)
Settings page: `ollama` (http://localhost:11434/v1, e.g. a 3B model), `gemini` (free tier key,
OpenAI endpoint) or `custom`. Keys: paste in Settings (saved to `~/.sanad/config.json`, never shown again)
or set an env var (`GEMINI_API_KEY`, `SANAD_API_KEY`). Small models that cannot call tools natively can
answer with one line `TOOL: name {json}` and it still works.

## Environments
`~/.sanad/envs/<name>/` holds `files/` (the only folder tools can touch), `env.json`
(instructions, permissions, always-allow list) and `memory.db` (notes, facts, chat, schedules).

## Permissions
Each tool has a risk: read, write, exec, net. Per environment: ask / allow / deny. "Always" is remembered per tool.
Scheduled runs are headless, so anything set to "ask" is denied there.

## Languages
Add `sanad/i18n/<code>.json` (copy `en.json`). Arabic, Persian, Urdu, Hebrew switch to RTL automatically.

## Add a tool
Drop a `.py` file in `sanad/tools/` (or `~/.sanad/plugins/`), see `sanad/core/registry.py`.

## Tools
files: fs_list fs_read fs_write fs_append fs_delete fs_search · shell_run · web_fetch web_search ·
notes/memory: note_add note_list note_search note_delete remember recall forget ·
schedule_add schedule_list schedule_remove · word_write (RTL .docx) word_read · csv_read kb_search calc now env_info

Not done yet: streaming replies, desktop control, browser automation, MCP, issue trackers, voice.
