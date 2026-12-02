"""The agent loop. No HTTP in here, so any host app can import and call `Agent.ask`.

Small-model friendly: short system prompt, few tool descriptions per call, and a text
fallback ("TOOL: name {json}") for models that cannot do native tool calls.
"""
import json
import re
import time
from . import config, i18n, permissions, provider, registry
from .envs import Env

FALLBACK = re.compile(r"TOOL:\s*([a-z_0-9]+)\s*(\{.*\})?", re.S)

SYSTEM = {
    "ar": "أنت «سند»، مساعد ذكي خفيف. أجب بالعربية الواضحة ما لم يطلب المستخدم غير ذلك. "
          "استعمل الأدوات عند الحاجة وكن مختصرا. ",
    "en": "You are Sanad, a light assistant. Answer briefly and use tools when needed. ",
}
FALLBACK_NOTE = ("If you cannot call tools natively, write one line: TOOL: name {\"arg\": \"value\"} "
                 "and wait for the result. Available tools: ")


LITE_TOOLS = ("calc", "now", "fs_list", "fs_read", "fs_write", "note_add", "note_list", "remember", "recall", "web_search")
LITE_SYSTEM = {
    "ar": "أنت «سند». أجب بالعربية في جملة أو جملتين. استعمل أداة واحدة فقط عند الحاجة، ثم أجب من نتيجتها.",
    "en": "You are Sanad. Answer in one or two short sentences. Use one tool only when needed, then answer from its result.",
}


def lite_specs(specs, enabled):
    """Small local models: few tools with one-line descriptions (a user-chosen tool list wins)."""
    keep = [s for s in specs if enabled or s["function"]["name"] in LITE_TOOLS]
    out = []
    for s in keep:
        f = dict(s["function"]); f["description"] = re.split(r"[.\n]", f["description"])[0][:90]
        out.append({"type": "function", "function": f})
    return out


def lite_msgs(msgs, system):
    """Short context: tiny system prompt, last 4 history messages, then the current turn as is."""
    rest = msgs[1:]
    lu = max((i for i, m in enumerate(rest) if m["role"] == "user" and not str(m.get("content", "")).startswith("RESULT of ")), default=0)
    head = [m for m in rest[:lu] if m["role"] in ("user", "assistant") and not m.get("tool_calls")][-4:]
    while head and head[0]["role"] != "user":
        head = head[1:]
    tail = [dict(m, content=str(m.get("content", ""))[:1500]) if m["role"] == "tool" else m for m in rest[lu:]]
    return [{"role": "system", "content": system}] + head + tail


class Agent:
    def __init__(self, env_name: str, lang: str | None = None):
        self.cfg = config.load()
        self.env = Env(env_name)
        self.lang = lang or self.cfg["language"]
        registry.load_plugins()

    def _provider(self, st):
        p = config.provider(self.cfg, st.get("provider") or None)
        if st.get("model"):
            p["model"] = st["model"]
        return p

    def _chat(self, st, emit, msgs, specs, on_token=None):
        """Provider chain. Try each usable provider in order (pinned, then last working, then the
        chain). Busy, rate limited, gone model, bad key or unreachable -> next provider. Providers
        without a key never get here. Remembers the last working provider. Returns (message, prov)."""
        names = config.order(self.cfg, st.get("provider") or "")
        if not names:
            raise provider.ProviderError("no provider with a key is set up (settings > providers)")
        # "home" = the provider the user would expect to answer; a local model that is not running
        # (keyless, e.g. ollama) does not count unless it answered last time
        home = st.get("provider") or next((c["name"] for c in self.cfg["chain"] if c["name"] in names and (
            c["name"] not in config.KEYLESS or c["name"] == self.cfg.get("last_ok"))), names[0])
        started = []
        tok = (lambda x: (started.append(1), emit("token", {"text": x})) and None) if on_token else None
        last = None
        for i, name in enumerate(names):
            prov = config.provider(self.cfg, name)
            if st.get("model") and name == home:
                prov["model"] = st["model"]
            msgs_c, specs_c = msgs, specs
            if name == "ollama":
                stt = provider.ollama_status(prov["base_url"])
                if stt["state"] != "running":
                    err = provider.ProviderError(i18n.t(self.lang, "ollama_" + ("not_running" if stt["state"] == "not_running" else "no_model"), cmd=stt["pull"]), 0 if stt["state"] == "not_running" else 404)
                    err.prov = prov; last = err
                    if i + 1 < len(names):
                        continue
                    raise err
                prov["model"] = prov.get("model") or stt["pick"]
                prov["max_tokens"], prov["timeout"] = 700, 300
                msgs_c = lite_msgs(msgs, getattr(self, "_lite_system", LITE_SYSTEM["en"]))
                specs_c = lite_specs(specs, getattr(self, "_enabled", None))
            try:
                try:
                    m = provider.chat(prov, msgs_c, specs_c, on_token=tok, retries=True if i == len(names) - 1 else 1)
                except provider.ProviderError as e:
                    m = self._recover_model(prov, e, st, msgs_c, specs_c, tok, emit)
                    if m is None:
                        raise
            except provider.ProviderError as e:
                e.prov = prov
                last = e
                if started or not provider.next_provider_worthy(e):
                    raise
                if i + 1 < len(names):
                    if e.status == 0 and name in config.KEYLESS:   # local model not running: same as absent
                        if home == name:
                            home = names[i + 1]
                    else:
                        emit("notice", {"text": f"{name} failed ({e.status or 'unreachable'}), next provider"})
                    continue
                raise
            if name != self.cfg.get("last_ok") or time.time() - float(self.cfg.get("last_ok_ts") or 0) > 60:
                c2 = config.load(); c2["last_ok"] = name; c2["last_ok_ts"] = time.time(); config.save(c2)
                self.cfg["last_ok"], self.cfg["last_ok_ts"] = name, c2["last_ok_ts"]
            if name != home and not m.get("tool_calls"):
                m["content"] = f"{i18n.t(self.lang, 'provider_fallback', old=home, new=name)}\n" + (m.get("content") or "")
            emit("provider", {"name": name})
            return m, prov
        raise last

    def _model_hint(self, prov, e):
        if not provider.is_model_missing(e):
            return str(e)
        try:
            ids = provider.list_models(prov)[:10]
        except Exception:
            ids = []
        return f"{e} | model '{prov.get('model')}'" + (f" | available: {', '.join(ids)}" if ids else "")

    def _recover_model(self, prov, e, st, msgs, specs, on_token, emit):
        """Model gone (404): ask the provider for its model list, switch to an available flash model
        (Gemini style), remember it, retry once. Returns the reply message or None."""
        if not provider.is_model_missing(e) or prov.get("_retried"):
            return None
        prov["_retried"] = True
        try:
            if prov.get("name") == "ollama":
                new = provider.ollama_status(prov["base_url"], fresh=True)["pick"]
            else:
                new = provider.pick_flash(provider.list_models(prov))
        except Exception:
            return None
        if not new or new == prov["model"]:
            return None
        old, prov["model"] = prov["model"], new
        if not st.get("model"):  # saved globally unless this environment pins its own model
            cfg = config.load()
            cfg["providers"].setdefault(prov["name"], {})["model"] = new
            config.save(cfg)
        emit("notice", {"text": f"model {old} unavailable, using {new}"})
        try:
            m = provider.chat(prov, msgs, specs, on_token=on_token)
        except provider.ProviderError:
            return None
        m["content"] = (m.get("content") or "") if m.get("tool_calls") else f"({i18n.t(self.lang, 'model_switched', old=old, new=new)})\n" + (m.get("content") or "")
        return m

    def system_prompt(self, st):
        parts = [SYSTEM.get(self.lang, SYSTEM["en"]), st.get("system_prompt", "")]
        with self.env.db() as c:
            facts = [r["fact"] for r in c.execute("SELECT fact FROM memory ORDER BY id DESC LIMIT 20")]
        if facts:
            parts.append("Known facts: " + "; ".join(facts))
        parts.append(f"Environment: {self.env.name}. Time: {time.strftime('%Y-%m-%d %H:%M')}.")
        return "\n".join(p for p in parts if p)

    def ask(self, text: str, asker=None, on_event=None, save=True, on_token=None):
        """Run one user turn. Returns the final answer text."""
        emit = on_event or (lambda *a: None)
        st = self.env.settings()
        prov = self._provider(st)
        enabled = st.get("enabled_tools") or None
        self._enabled = enabled
        self._lite_system = LITE_SYSTEM.get(self.lang, LITE_SYSTEM["en"]) + ((" " + st["system_prompt"]) if st.get("system_prompt") else "")
        specs = registry.specs(enabled)
        names = ", ".join(s["function"]["name"] for s in specs)
        msgs = [{"role": "system", "content": self.system_prompt(st) + "\n" + FALLBACK_NOTE + names}]
        msgs += self.env.history(12)
        msgs.append({"role": "user", "content": text})
        if save:
            self.env.add_message("user", text)
        ctx = registry.Context(self.env, self.lang)
        answer = ""
        for _ in range(int(st.get("max_steps", 8))):
            try:
                m, prov = self._chat(st, emit, msgs, specs, on_token=bool(on_token))
            except provider.ProviderError as e:
                answer = i18n.t(self.lang, "provider_error", err=self._model_hint(getattr(e, "prov", prov), e))
                break
            calls = m.get("tool_calls") or []
            content = m.get("content") or ""
            if not calls:
                fb = FALLBACK.search(content)
                if fb and fb.group(1) in registry.TOOLS:
                    try:
                        args = json.loads(fb.group(2) or "{}")
                    except Exception:
                        args = {}
                    calls = [{"id": "fb", "function": {"name": fb.group(1), "arguments": json.dumps(args)}, "_fb": True}]
            if not calls:
                answer = content
                break
            if any(c.get("_fb") for c in calls):
                msgs.append({"role": "assistant", "content": content})
            else:
                msgs.append({"role": "assistant", "content": content, "tool_calls": calls})
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except Exception:
                    args = {}
                emit("tool", {"name": name, "args": args})
                t = registry.TOOLS.get(name)
                if not t:
                    out = "error: unknown tool"
                elif not permissions.decide(st, t, args, asker):
                    out = i18n.t(self.lang, "denied")
                else:
                    out = registry.run(name, ctx, args)
                if st.pop("_dirty", False):
                    self.env.save_settings(st)
                emit("result", {"name": name, "result": out[:500]})
                if c.get("_fb"):
                    msgs.append({"role": "user", "content": f"RESULT of {name}: {out}"})
                else:
                    msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
        else:
            answer = i18n.t(self.lang, "too_many_steps")
        if save:
            self.env.add_message("assistant", answer)
        return answer
