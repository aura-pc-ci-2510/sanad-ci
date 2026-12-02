"""The agent loop. No HTTP in here, so any host app can import and call `Agent.ask`.

Small-model friendly: short system prompt, few tool descriptions per call, and a text
fallback ("TOOL: name {json}") for models that cannot do native tool calls.
"""
import json
import re
import time
from . import fast, booster, config, i18n, permissions, provider, registry, toolmeta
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
    "ar": "أنت «سند». أجب بلغة المستخدم (بالعربية إذا كتب بالعربية) في جملة أو جملتين. استعمل أداة واحدة فقط عند الحاجة، ثم أجب من نتيجتها.",
    "en": "You are Sanad. Always reply in the user's language, in one or two short sentences. Use one tool only when needed, then answer from its result.",
}


PROMPT_CAP = 1500   # estimated tokens (chars/2.5, generous) for a small local model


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
            g = self.cfg.get("gen") or {}
            prov["temperature"] = g.get("temperature", 0.3)
            if g.get("max_tokens"):
                prov["max_tokens"] = int(g["max_tokens"])
            if name == "ollama":
                stt = provider.ollama_status(prov["base_url"])
                if stt["state"] != "running":
                    err = provider.ProviderError(i18n.t(self.lang, "ollama_" + ("not_running" if stt["state"] == "not_running" else "no_model"), cmd=stt["pull"]), 0 if stt["state"] == "not_running" else 404)
                    err.prov = prov; last = err
                    if i + 1 < len(names):
                        continue
                    raise err
                prov["model"] = prov.get("model") or stt["pick"]
                o = self.cfg.get("ollama_opts") or {}
                prov["max_tokens"], prov["timeout"] = int(o.get("max_tokens") or 700), int(o.get("timeout") or 300)
                prov["temperature"] = o.get("temperature", 0.2)
                msgs_c, specs_c = self._small_model_prompt(msgs, specs)
                ctx = int(o.get("num_ctx") or 2048)
                bo = {**booster.DEFAULT, **(self.cfg.get("booster") or {})}
                if bo["auto_ctx"]:
                    ctx = booster.auto_ctx(msgs_c, specs_c, prov["max_tokens"], int(bo["max_ctx"]))
                if bo.get("warm"):      # same context as the warm-up, so Ollama never reloads the model
                    ctx = max(ctx, int(o.get("num_ctx") or 2048))
                ka = o.get("keep_alive", "2m")
                ka = int(ka) if str(ka).lstrip("-").isdigit() else ka
                prov["extra_body"] = {"keep_alive": ka, "options": {"num_ctx": ctx}}
                self.last_ctx = ctx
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

    def _small_model_prompt(self, msgs, specs):
        """Prompt for a small local model. With the booster: routed tools (3-6), Arabic few-shot,
        only the memory related to the request, and a stable prefix (no clock, sorted tools)."""
        bo = {**booster.DEFAULT, **(self.cfg.get("booster") or {})}
        enabled = getattr(self, "_enabled", None)
        base = getattr(self, "_lite_system", LITE_SYSTEM["en"])
        if not bo["route"]:
            specs_c = lite_specs(specs, enabled)
        else:
            sticky = [n for n in getattr(self, "_used", []) if any(s["function"]["name"] == n for s in specs)]
            specs_c = booster.route(getattr(self, "_cur_text", ""), specs, toolmeta.info, bo["k"], sticky)
        names = [s["function"]["name"] for s in specs_c]
        text = getattr(self, "_cur_text", "")
        addendum = ""
        if bo.get("stable") and bo["route"] and not getattr(self, "_chitchat", False):
            # Stable prefix: system text and tool list are the same for every request, so the server's
            # prompt cache is reused. Per-request tools, examples and memory go into the user turn.
            core = [s for s in specs if s["function"]["name"] in booster.CORE and (not enabled or s["function"]["name"] in enabled)]
            core.sort(key=lambda x: x["function"]["name"])
            core_names = [s["function"]["name"] for s in core]
            extra = [s for s in specs_c if s["function"]["name"] not in core_names]
            sysmsg = base + (booster.fewshot(core_names) if bo["fewshot"] else "")
            lines = []
            for s in extra:
                f = s["function"]
                props = ",".join((f.get("parameters") or {}).get("properties", {}).keys())
                desc = re.split(r"[.\n]", f["description"])[0][:70]
                lines.append(f"- {f['name']}({props}): {desc}")
            if lines:
                addendum = "\n[Extra tools, call as TOOL: name {json}]\n" + "\n".join(lines)
                if bo["fewshot"]:
                    addendum += booster.fewshot([s["function"]["name"] for s in extra])
            if bo["memory"]:
                addendum += self._related_memory(text)
            specs_c = core
        else:
            sysmsg = base
            if bo["fewshot"]:
                sysmsg += booster.fewshot(names)
            if bo["memory"]:
                sysmsg += self._related_memory(text)
        if not bo["prefix"]:
            sysmsg += f"\nTime: {time.strftime('%Y-%m-%d %H:%M')}."
        if getattr(self, "_chitchat", False):
            specs_c = []
            sysmsg = base
        lm = lite_msgs(msgs, sysmsg)
        if addendum:
            for i in range(len(lm) - 1, 0, -1):
                if lm[i]["role"] == "user" and not str(lm[i].get("content", "")).startswith("RESULT of "):
                    lm[i] = dict(lm[i], content=str(lm[i]["content"]) + addendum)
                    break
        m2, s2 = booster.cap_prompt(lm, specs_c, PROMPT_CAP)
        self.last_prefix = json.dumps([m2[0], s2], sort_keys=True, ensure_ascii=False)
        self.last_prompt_tokens = booster.est_tokens(m2, s2)
        return m2, s2

    def _related_memory(self, text):
        try:
            with self.env.db() as c:
                facts = [r["fact"] for r in c.execute("SELECT fact FROM memory ORDER BY id DESC LIMIT 200")]
                notes = [f"{r['title']}: {r['body']}"[:160] for r in c.execute("SELECT title, body FROM notes ORDER BY id DESC LIMIT 100")]
        except Exception:
            return ""
        rel = booster.relevant(text, facts, 4) + booster.relevant(text, notes, 2)
        return ("\nمعلومات ذات صلة: " + "؛ ".join(rel)) if rel else ""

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

    def _turn(self, text, asker, emit, on_token, extra=""):
        """One model/tool loop for one request. Returns (answer, info)."""
        self._cur_text = text
        self._chitchat = booster.is_chitchat(text)
        st = self.env.settings()
        prov = self._provider(st)
        enabled = st.get("enabled_tools") or None
        self._enabled = enabled
        self._lite_system = LITE_SYSTEM.get(self.lang, LITE_SYSTEM["en"]) + ((" " + st["system_prompt"]) if st.get("system_prompt") else "")
        specs = registry.specs(enabled)
        names = ", ".join(s["function"]["name"] for s in specs)
        msgs = [{"role": "system", "content": self.system_prompt(st) + "\n" + FALLBACK_NOTE + names}]
        msgs += self.env.history(12)
        msgs.append({"role": "user", "content": text + extra})
        ctx = registry.Context(self.env, self.lang)
        answer = ""
        bo = {**booster.DEFAULT, **(self.cfg.get("booster") or {})}
        info = {"risky": False, "tools": []}
        retried = False
        self._used = []
        seen, last_out, stop = {}, "", False
        for _ in range(int(st.get("max_steps", 8))):
            try:
                m, prov = self._chat(st, emit, msgs, specs, on_token=bool(on_token))
            except provider.ProviderError as e:
                answer = i18n.t(self.lang, "provider_error", err=self._model_hint(getattr(e, "prov", prov), e))
                break
            calls = m.get("tool_calls") or []
            content = m.get("content") or ""
            if not calls:
                allowed = {n: registry.TOOLS[n] for n in registry.TOOLS if not enabled or n in enabled}
                if self._chitchat:
                    allowed = {}
                pc = booster.parse_call(content, allowed) if (bo["repair"] or "```" in content) else None
                if pc is None and not bo["repair"] and allowed:
                    fb = FALLBACK.search(content)
                    if fb and fb.group(1) in allowed:
                        try:
                            pc = (fb.group(1), json.loads(fb.group(2) or "{}"), True)
                        except Exception:
                            pc = (fb.group(1), {}, True)
                bad = bo["repair"] and pc is not None and (not pc[2] or not pc[0] or booster.missing_required(allowed[pc[0]], pc[1]))
                if bad and not retried:      # one strict retry with the exact format
                    retried = True
                    msgs.append({"role": "assistant", "content": content})
                    names_hint = pc[0] if pc and pc[0] else "calc"
                    msgs.append({"role": "user", "content": 'Wrong format. Reply with ONE line only: TOOL: ' + names_hint + ' {"arg": "value"}'})
                    continue
                if pc is not None and pc[0] and pc[2] and not bad and not (pc[0] in allowed and booster.missing_required(allowed[pc[0]], pc[1])):
                    calls = [{"id": "fb", "function": {"name": pc[0], "arguments": json.dumps(pc[1], ensure_ascii=False)}, "_fb": True}]
            if not calls:
                answer = content
                break
            if any(c.get("_fb") for c in calls):
                msgs.append({"role": "assistant", "content": content})
            else:
                msgs.append({"role": "assistant", "content": content, "tool_calls": calls})
            ran_ok = False
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except Exception:
                    args = {}
                sig = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
                if sig in seen:      # loop guard: same tool, same arguments a second time -> stop
                    answer = i18n.t(self.lang, "loop_stop") + " " + seen[sig][:300]
                    stop = True
                    break
                emit("tool", {"name": name, "args": args})
                info["tools"].append(name)
                t = registry.TOOLS.get(name)
                if not t:
                    out = "error: unknown tool"
                elif not permissions.decide(st, t, args, asker):
                    out = i18n.t(self.lang, "denied")
                else:
                    cached = booster.tool_cache_get(name, args) if bo["cache"] else None
                    ran_ok = True
                    out = cached if cached is not None else registry.run(name, ctx, args)
                    if cached is None and bo["cache"] and not out.startswith("error"):
                        booster.tool_cache_put(name, args, out)
                    if t["risk"] in ("write", "exec"):
                        info["risky"] = True
                    if name not in self._used:
                        self._used.append(name)
                if st.pop("_dirty", False):
                    self.env.save_settings(st)
                seen[sig] = out
                last_out = out
                emit("result", {"name": name, "result": out[:500]})
                if c.get("_fb"):
                    msgs.append({"role": "user", "content": f"RESULT of {name}: {out}"})
                else:
                    msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
            if stop:
                break
            if bo.get("tpl") and len(calls) == 1 and ran_ok:
                sent = fast.tool_sentence(name, args, out, text)
                if sent:      # final sentence from a per-tool template: no second model call
                    answer = sent
                    break
        else:
            # step limit: never a bare error. Give the last result, or the last model text.
            tail = last_out or content
            answer = (i18n.t(self.lang, "too_many_steps") + " " + tail[:300]).strip() if last_out else (content.strip() or i18n.t(self.lang, "too_many_steps"))
            if self._chitchat:
                answer = i18n.t(self.lang, "chitchat_fallback")
        return answer, info

    def _facts_sig(self):
        try:
            with self.env.db() as c:
                return str(c.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM memory").fetchone()[:]) + str(c.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM notes").fetchone()[:])
        except Exception:
            return ""

    def _selfcheck(self, text, answer, info, st, emit):
        """Optional one-line check after a risky action. Never replaces the answer, only adds a warning."""
        msgs = [{"role": "system", "content": "Check the answer against the request. Reply exactly OK, or NO: <short reason>."},
                {"role": "user", "content": f"Request: {text[:300]}\nTools run: {', '.join(info['tools'])}\nAnswer: {answer[:500]}"}]
        try:
            prov = self._provider(st)
            m = provider.chat(prov, msgs, None, retries=False)
            r = (m.get("content") or "").strip()
            if r.upper().startswith("NO"):
                return answer + "\n(" + i18n.t(self.lang, "selfcheck_warn", why=r[2:].lstrip(": ")[:120]) + ")"
        except provider.ProviderError:
            pass
        return answer

    def ask(self, text: str, asker=None, on_event=None, save=True, on_token=None):
        """Run one user turn. Returns the final answer text."""
        emit = on_event or (lambda *a: None)
        st = self.env.settings()
        bo = {**booster.DEFAULT, **(self.cfg.get("booster") or {})}
        key = booster.ans_key(self.env.name, text, st.get("model") or self.cfg.get("last_ok", ""), self._facts_sig() + self.lang)
        self.last_fast = None
        if save:
            self.env.add_message("user", text)
        if bo.get("fast"):
            r = fast.try_fast(self, text, asker, emit, st)
            if r:
                if save:
                    self.env.add_message("assistant", r[0])
                return r[0]
        if bo["cache"]:
            hit = booster.ans_cache_get(key)
            if hit:
                emit("notice", {"text": "cache"})
                if save:
                    self.env.add_message("assistant", hit)
                return hit
        steps = booster.split_steps(text) if bo["plan"] else [text]
        used = {"risky": False, "tools": []}
        if len(steps) > 1:
            outs = []
            for i, stp in enumerate(steps, 1):
                extra = ("\n(Previous result: " + outs[-1][1][:300] + ")") if outs else ""
                emit("notice", {"text": f"step {i}/{len(steps)}: {stp[:60]}"})
                a, inf = self._turn(stp, asker, emit, on_token, extra)
                outs.append((stp, a))
                used["risky"] |= inf["risky"]; used["tools"] += inf["tools"]
            answer = "\n".join(f"{i}) {a}" for i, (_, a) in enumerate(outs, 1))
        else:
            answer, used = self._turn(text, asker, emit, on_token)
        if bo["selfcheck"] and used["risky"]:
            answer = self._selfcheck(text, answer, used, st, emit)
        if bo["cache"] and not used["tools"]:
            booster.ans_cache_put(key, text, answer)
        if save:
            self.env.add_message("assistant", answer)
        return answer
