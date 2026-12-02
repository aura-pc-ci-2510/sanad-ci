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

    def _chat(self, prov, emit, msgs, specs, on_token=None):
        """Call the provider (it retries 429/503 itself). If it is still busy or down, try the
        configured fallback provider once."""
        try:
            return provider.chat(prov, msgs, specs, on_token=on_token)
        except provider.ProviderError as e:
            fb = self.cfg.get("fallback") or ""
            if not provider.is_busy(e) or not fb or fb == prov.get("name") or prov.get("_fb"):
                raise
            p2 = config.provider(self.cfg, fb)
            if not p2.get("base_url") or not p2.get("model"):
                raise
            p2["_fb"] = True
            emit("notice", {"text": f"provider {prov.get('name')} busy, using {fb}"})
            m = provider.chat(p2, msgs, specs, on_token=on_token)
            m["content"] = (m.get("content") or "") if m.get("tool_calls") else f"({i18n.t(self.lang, 'provider_fallback', old=prov.get('name'), new=fb)})\n" + (m.get("content") or "")
            return m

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
            m = self._chat(prov, emit, msgs, specs, on_token=(lambda x: emit("token", {"text": x})) if on_token else None)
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
                m = self._chat(prov, emit, msgs, specs, on_token=(lambda x: emit("token", {"text": x})) if on_token else None)
            except provider.ProviderError as e:
                m = self._recover_model(prov, e, st, msgs, specs, on_token, emit)
                if m is None:
                    answer = i18n.t(self.lang, "provider_error", err=self._model_hint(prov, e))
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
