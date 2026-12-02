"""Measures what the booster can be measured on without a real model. Prints JSON.
Speed and answer quality on a real Ollama model cannot be measured here."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
os.environ["SANAD_HOME"] = tempfile.mkdtemp()
from sanad.core import booster, registry, toolmeta  # noqa: E402
import test_booster as tb  # noqa: E402

specs = registry.specs()
full_chars = len(json.dumps(specs, ensure_ascii=False))
hit, sizes, chars = 0, [], []
t0 = time.perf_counter()
for q, t in tb.ROUTE_SET:
    r = booster.route(q, specs, toolmeta.info, 5)
    names = [s["function"]["name"] for s in r]
    hit += t in names; sizes.append(len(names)); chars.append(len(json.dumps(r, ensure_ascii=False)))
route_ms = (time.perf_counter() - t0) * 1000 / len(tb.ROUTE_SET)
bad = ["{'name': 'calc', 'parameters': {'expression': '6*7',},}", 'TOOL: calc {"expression": "6*7"', "TOOL: calc {'expression': '6*7'}",
       '```json\n{"name": "calc", "arguments": {"expression": "6*7"}}\n```', "{name: 'calc', arguments: {expression: '6*7'}}",
       'Sure! TOOL: calc {"expression": "6*7"} done', '{"name":"calc","parameters":"{\\"expression\\": \\"6*7\\"}"}']
ok = sum(1 for b in bad if (lambda p: p and p[2] and p[0] == "calc" and p[1].get("expression") == "6*7")(booster.parse_call(b, registry.TOOLS)))
from sanad.core.agent import LITE_SYSTEM, PROMPT_CAP
pt = []
for q, t in tb.ROUTE_SET:
    r = booster.route(q, specs, toolmeta.info, 5)
    sysm = LITE_SYSTEM["ar"] + booster.fewshot([x["function"]["name"] for x in r])
    m2, s2 = booster.cap_prompt([{"role": "system", "content": sysm}, {"role": "user", "content": q}], r, PROMPT_CAP)
    pt.append(booster.est_tokens(m2, s2))
from sanad.core import fast as fastm, envs, config as cfgm, provider as provm
from sanad.core.agent import Agent
import statistics
envs.create("bench")
c0 = cfgm.load(); c0["booster"].update(fast=True, tpl=True, stable=True, warm=False); cfgm.save(c0)
provm.chat = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("model called"))
FQ = ["مرحبا", "كم الساعة", "احسب 12*7", "اعرض الملفات", "اضف ملاحظة: قياس", "ماذا تتذكر", "من انت", "حول 5 كم إلى ميل", "مهامي", "what time is it"]
Agent("bench", "ar").ask("احسب 1+1", save=False)
fms = []
for q in FQ:
    xs = []
    for _ in range(20):
        t1 = time.perf_counter(); Agent("bench", "ar").ask(q, save=False); xs.append((time.perf_counter() - t1) * 1000)
    fms.append(statistics.median(xs))
mt = time.perf_counter()
for _ in range(2000):
    for q in FQ: fastm.match(q)
match_ms = (time.perf_counter() - mt) * 1000 / (2000 * len(FQ))
from sanad.core import agent as agmod
TOK = []
def n_prefix(stable):
    c = cfgm.load(); c["booster"]["stable"] = stable; cfgm.save(c)
    out = set()
    TOK.clear()
    for q, _t in tb.ROUTE_SET:
        ag = Agent("bench", "ar"); ag._enabled = None; ag._used = []; ag._cur_text = q; ag._chitchat = False; ag._lite_system = agmod.LITE_SYSTEM["ar"]
        ag._small_model_prompt([{"role": "system", "content": "x"}, {"role": "user", "content": q}], registry.specs(None))
        out.add(ag.last_prefix); TOK.append(ag.last_prompt_tokens)
    return len(out)
pre_stable = n_prefix(True); tok_stable = list(TOK); pre_routed = n_prefix(False)
a = "SYSTEM prompt " * 20 + "Time: 21:44"; b2 = "SYSTEM prompt " * 20 + "Time: 21:45"
out = {
    "tools_total": len(specs),
    "route_recall_at_5": round(hit / len(tb.ROUTE_SET), 3), "route_cases": len(tb.ROUTE_SET),
    "route_avg_tools": round(sum(sizes) / len(sizes), 2), "route_ms_per_request": round(route_ms, 3),
    "tool_schema_chars_full": full_chars, "tool_schema_chars_routed_avg": int(sum(chars) / len(chars)),
    "tool_schema_reduction_pct": round(100 * (1 - (sum(chars) / len(chars)) / full_chars), 1),
    "prompt_tokens_est_avg": int(sum(pt) / len(pt)), "prompt_tokens_est_max": max(pt), "prompt_cap": PROMPT_CAP,
    "fast_path_ms_median_per_request": round(statistics.median(fms), 2), "fast_path_ms_worst_median": round(max(fms), 2),
    "fast_match_ms": round(match_ms, 4), "fast_queries": len(FQ),
    "distinct_prompt_prefixes_over_28_requests": {"stable_mode": pre_stable, "routed_per_request_mode": pre_routed},
    "stable_mode_prompt_tokens_est": {"avg": int(sum(tok_stable) / len(tok_stable)), "max": max(tok_stable)},
    "repair_parsed": f"{ok}/{len(bad)}",
    "auto_ctx_small_prompt": booster.auto_ctx([{"role": "user", "content": "hi"}], None, 300, 4096),
    "note": "The routing cases were written together with the keyword hints, so recall is optimistic. Prompt size, routing recall and parsing are measured. Real speed and answer quality need a real model.",
}
print(json.dumps(out, ensure_ascii=False, indent=2))
