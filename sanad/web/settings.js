"use strict";
/* Settings area: grouped sections with search. Builds the DOM with textContent only. */
const SL = {
  ar: {
    search: "ابحث في الإعدادات…", general: "عام", language: "اللغة", active_env: "البيئة الحالية", appearance: "المظهر",
    font: "حجم الخط", f_normal: "عادي", f_large: "كبير", f_xl: "كبير جدًا", compact: "عرض مضغوط",
    models: "النماذج والمزوّدون", gen: "الإنشاء", temperature: "الحرارة (الإبداع)", max_tokens: "أقصى طول للرد (0 = الافتراضي)",
    ollama: "ضبط Ollama", keep_alive: "إبقاء النموذج في الذاكرة", num_ctx: "حجم السياق", o_timeout: "مهلة الانتظار (ثانية)",
    free_ram: "حرّر الذاكرة الآن", freed: "تم التحرير", free_fail: "تعذّر (Ollama لا يعمل؟)",
    ka_0: "تحرير فوري بعد كل رد", ka_1m: "دقيقة", ka_2m: "دقيقتان", ka_5m: "5 دقائق", ka_30m: "30 دقيقة", ka_1h: "ساعة", ka_inf: "دائمًا",
    ollama_note: "الذاكرة أقل مع سياق أصغر ومدة بقاء أقصر. قد يتجاهل Ollama بعض هذه القيم في واجهة OpenAI.",
    booster: "المعزّز (نموذج صغير أسرع وأذكى)", b_route: "اختيار الأدوات المناسبة فقط (3 إلى 6)", b_fewshot: "أمثلة عربية قصيرة لكل أداة",
    b_memory: "ذاكرة ذات صلة فقط", b_prefix: "بداية ثابتة للطلب (إعادة استعمال ذاكرة الخادم)", b_auto_ctx: "حجم سياق تلقائي",
    b_repair: "إصلاح صيغة الأداة وإعادة محاولة واحدة", b_plan: "تقسيم الطلبات المتعددة الخطوات", b_cache: "تخزين مؤقت للردود ونتائج الأدوات",
    b_selfcheck: "مراجعة ذاتية بعد الإجراءات الخطرة",
    b_fast: "المسار السريع: ردود فورية للطلبات الشائعة بلا نموذج", b_warm: "تسخين النموذج عند التشغيل (يبقى في الذاكرة)", b_tpl: "جملة عربية جاهزة بعد الأداة (بلا نداء ثانٍ للنموذج)", b_stable: "بداية ثابتة: أدوات أساسية ثابتة والباقي يُضاف للطلب", warm_now: "سخّن النموذج الآن", warmed: "جاهز", b_k: "عدد الأدوات المقترحة", b_max_ctx: "أقصى سياق",
    booster_note: "يُطبَّق على Ollama فقط (التقسيم والتخزين المؤقت للجميع). المراجعة الذاتية تطلب نداءً إضافيًا.",
    tools: "الأدوات والأذونات", enabled: "مفعّلة", level: "المستوى", l_default: "حسب النوع", l_ask: "اسأل", l_allow: "اسمح", l_deny: "امنع",
    all_on: "تفعيل الكل", all_off: "إيقاف الكل", tools_count: "أداة", save: "حفظ", saved: "تم الحفظ",
    g_files: "الملفات", g_documents: "المستندات", g_text: "النصوص", g_data: "البيانات", g_math: "الحساب والتحويل", g_dates: "التواريخ",
    g_notes: "الملاحظات والمهام والذاكرة", g_web: "الويب", g_system: "النظام", g_automation: "الأتمتة والأوامر",
    envs: "البيئات والموافقات", steps: "أقصى خطوات للطلب", policy: "سياسة الأذونات حسب النوع", always: "المسموح دائمًا",
    none: "لا شيء", remove: "إزالة", p_read: "قراءة", p_write: "كتابة", p_exec: "تنفيذ", p_net: "إنترنت",
    memory: "الذاكرة والبيانات", clear_memory: "مسح الذاكرة", clear_notes: "مسح الملاحظات", clear_history: "مسح المحادثة", clear_sched: "مسح الجدولة",
    sure: "اضغط مرة أخرى للتأكيد", done: "تم",
    storage: "التخزين والسجلات", path: "المسار", total: "الحجم الكلي", files: "ملفات", messages: "رسائل", notes: "ملاحظات", facts: "معلومات",
    advanced: "متقدم", pin_provider: "مزوّد هذه البيئة", pin_model: "نموذج هذه البيئة", auto: "تلقائي", reset: "إعادة الإعدادات الافتراضية (المفاتيح تبقى)",
    version: "الإصدار", sysprompt: "تعليمات النظام لهذه البيئة", no_results: "لا نتائج",
  },
  en: {
    search: "Search settings…", general: "General", language: "Language", active_env: "Current environment", appearance: "Appearance",
    font: "Font size", f_normal: "Normal", f_large: "Large", f_xl: "Extra large", compact: "Compact layout",
    models: "Models and providers", gen: "Generation", temperature: "Temperature (creativity)", max_tokens: "Max reply length (0 = default)",
    ollama: "Ollama tuning", keep_alive: "Keep model in memory", num_ctx: "Context size", o_timeout: "Timeout (seconds)",
    free_ram: "Free RAM now", freed: "Freed", free_fail: "Failed (is Ollama running?)",
    ka_0: "Free right after each reply", ka_1m: "1 minute", ka_2m: "2 minutes", ka_5m: "5 minutes", ka_30m: "30 minutes", ka_1h: "1 hour", ka_inf: "Always",
    ollama_note: "Less RAM with a smaller context and a shorter keep time. Ollama may ignore some of these on its OpenAI endpoint.",
    booster: "Booster (smaller model, faster and smarter)", b_route: "Route only the matching tools (3 to 6)", b_fewshot: "Short Arabic example per tool",
    b_memory: "Only related memory", b_prefix: "Stable prompt start (server prompt-cache reuse)", b_auto_ctx: "Automatic context size",
    b_repair: "Repair tool-call format and retry once", b_plan: "Split multi-step requests", b_cache: "Cache replies and tool results",
    b_selfcheck: "Self-check after risky actions",
    b_fast: "Fast path: instant replies for common requests, no model", b_warm: "Warm the model at start (stays in RAM)", b_tpl: "Ready sentence after a tool (no second model call)", b_stable: "Stable prefix: fixed core tools, the rest added to the request", warm_now: "Warm the model now", warmed: "Ready", b_k: "Tools suggested", b_max_ctx: "Max context",
    booster_note: "Prompt changes apply to Ollama only (planning and caching apply to all). Self-check costs one extra call.",
    tools: "Tools and permissions", enabled: "Enabled", level: "Level", l_default: "By type", l_ask: "Ask", l_allow: "Allow", l_deny: "Deny",
    all_on: "Enable all", all_off: "Disable all", tools_count: "tools", save: "Save", saved: "Saved",
    g_files: "Files", g_documents: "Documents", g_text: "Text", g_data: "Data", g_math: "Math and convert", g_dates: "Dates",
    g_notes: "Notes, tasks and memory", g_web: "Web", g_system: "System", g_automation: "Automation and commands",
    envs: "Environments and approvals", steps: "Max steps per request", policy: "Permission policy by type", always: "Always allowed",
    none: "none", remove: "Remove", p_read: "Read", p_write: "Write", p_exec: "Run", p_net: "Internet",
    memory: "Memory and data", clear_memory: "Clear memory", clear_notes: "Clear notes", clear_history: "Clear chat", clear_sched: "Clear schedules",
    sure: "Press again to confirm", done: "Done",
    storage: "Storage and logs", path: "Path", total: "Total size", files: "files", messages: "messages", notes: "notes", facts: "facts",
    advanced: "Advanced", pin_provider: "This environment's provider", pin_model: "This environment's model", auto: "auto", reset: "Reset settings to defaults (keys are kept)",
    version: "Version", sysprompt: "System prompt for this environment", no_results: "No results",
  },
};
const sl = (k) => (SL[S.config.language] || SL.en)[k] || SL.en[k] || k;

function el(t, c, x) { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; }

function field(label, input, keys) {
  const w = el("div", "fld"); w.dataset.k = (label + " " + (keys || "")).toLowerCase();
  w.append(el("label", "", label), input);
  return w;
}
function sel(opts, val, onch) {
  const s = document.createElement("select");
  opts.forEach(([v, t]) => s.add(new Option(t, v)));
  s.value = String(val);
  if (s.value !== String(val)) s.value = opts[0][0];
  s.onchange = () => onch(s.value);
  return s;
}
function num(val, onch, step) {
  const i = el("input"); i.type = "number"; i.value = val; if (step) i.step = step; i.dir = "ltr";
  i.oninput = () => onch(i.value);
  return i;
}
function check(label, val, onch, keys) {
  const w = el("label", "chk"); w.dataset.k = (label + " " + (keys || "")).toLowerCase();
  const c = el("input"); c.type = "checkbox"; c.checked = !!val; c.onchange = () => onch(c.checked);
  w.append(c, el("span", "", label));
  return w;
}
function section(id, title, open) {
  const d = el("details", "sec"); d.id = "sec-" + id; d.open = !!open;
  d.append(el("summary", "", title));
  const b = el("div", "secbody"); d.append(b);
  return [d, b];
}
const saveBar = (fn) => {
  const w = el("div", "row"), b = el("button", "", sl("save")), m = el("span", "muted", "");
  b.onclick = async () => { await fn(); m.textContent = sl("saved"); };
  w.append(b, m); return w;
};

async function buildSettings() {
  const root = $("sets"), legacy = $("legacy");
  ["lang", "chainbox"].forEach((id) => legacy.appendChild($(id)));
  root.innerHTML = "";
  const cfg = S.config;
  let es = {};
  try { es = (await api("/api/env?env=" + encodeURIComponent(env))).settings || {}; } catch (e) { es = {}; }
  const gen = cfg.gen || {}, oo = cfg.ollama_opts || {}, bo = cfg.booster || {}, ui = cfg.ui || {};
  const cfgSave = (patch) => api("/api/config", patch);

  // general
  let [d, b] = section("general", sl("general"), true); root.append(d);
  const lang = $("lang"); b.append(field(sl("language"), lang, "language لغة"));
  b.append(field(sl("active_env"), sel(S.envs.map((n) => [n, n]), cfg.active_env, async (v) => { await cfgSave({active_env: v}); env = v; await loadState(); loadEnv(); }), "environment بيئة"));

  // appearance
  [d, b] = section("appearance", sl("appearance")); root.append(d);
  b.append(field(sl("font"), sel([["normal", sl("f_normal")], ["large", sl("f_large")], ["xl", sl("f_xl")]], ui.font || "normal", async (v) => { await cfgSave({ui: {font: v}}); applyUi({font: v, compact: ui.compact}); }), "font خط"));
  b.append(check(sl("compact"), ui.compact, async (v) => { await cfgSave({ui: {compact: v}}); applyUi({font: ui.font, compact: v}); }, "compact مضغوط"));

  // models
  [d, b] = section("models", sl("models")); root.append(d);
  b.append($("chainbox"));
  b.append(el("h4", "", sl("gen")));
  const g1 = num(gen.temperature ?? 0.3, (v) => (gen.temperature = v), 0.1), g2 = num(gen.max_tokens ?? 0, (v) => (gen.max_tokens = v));
  b.append(field(sl("temperature"), g1, "temperature"), field(sl("max_tokens"), g2, "tokens"));
  b.append(saveBar(() => cfgSave({gen: {temperature: gen.temperature, max_tokens: gen.max_tokens}})));

  // ollama
  [d, b] = section("ollama", sl("ollama")); root.append(d);
  const ka = [["0", sl("ka_0")], ["1m", sl("ka_1m")], ["2m", sl("ka_2m")], ["5m", sl("ka_5m")], ["30m", sl("ka_30m")], ["1h", sl("ka_1h")], ["-1", sl("ka_inf")]];
  b.append(field(sl("keep_alive"), sel(ka, oo.keep_alive ?? "2m", (v) => (oo.keep_alive = v)), "keep_alive ram"));
  b.append(field(sl("num_ctx"), sel([1024, 2048, 4096, 8192].map((n) => [n, String(n)]), oo.num_ctx ?? 2048, (v) => (oo.num_ctx = +v)), "num_ctx context"));
  b.append(field(sl("temperature"), num(oo.temperature ?? 0.2, (v) => (oo.temperature = v), 0.1), "temperature"));
  b.append(field(sl("max_tokens"), num(oo.max_tokens ?? 700, (v) => (oo.max_tokens = v)), "tokens"));
  b.append(field(sl("o_timeout"), num(oo.timeout ?? 300, (v) => (oo.timeout = v)), "timeout"));
  b.append(el("p", "muted", sl("ollama_note")));
  const fr = el("button", "ghost", sl("free_ram")), frm = el("span", "muted", "");
  fr.onclick = async () => { const r = await api("/api/ollama/unload", {}); frm.textContent = r.ok ? sl("freed") : sl("free_fail"); };
  const row = el("div", "row"); row.append(fr, frm); b.append(row);
  b.append(saveBar(() => cfgSave({ollama_opts: {keep_alive: oo.keep_alive, num_ctx: oo.num_ctx, temperature: oo.temperature, max_tokens: oo.max_tokens, timeout: oo.timeout}})));

  // booster
  [d, b] = section("booster", sl("booster")); root.append(d);
  ["fast", "warm", "tpl", "stable", "route", "fewshot", "memory", "prefix", "auto_ctx", "repair", "plan", "cache", "selfcheck"].forEach((k) => b.append(check(sl("b_" + k), bo[k], (v) => (bo[k] = v), "booster")));
  b.append(field(sl("b_k"), sel([3, 4, 5, 6].map((n) => [n, String(n)]), bo.k ?? 5, (v) => (bo.k = +v)), "tools"));
  b.append(field(sl("b_max_ctx"), sel([2048, 4096, 8192].map((n) => [n, String(n)]), bo.max_ctx ?? 4096, (v) => (bo.max_ctx = +v)), "context"));
  b.append(el("p", "muted", sl("booster_note")));
  const wb = el("button", "ghost", sl("warm_now")), wm = el("span", "muted", "");
  wb.onclick = async () => { wm.textContent = "…"; const r = await api("/api/ollama/warm", {}); wm.textContent = r.ok ? sl("warmed") : sl("free_fail"); };
  const wr = el("div", "row"); wr.append(wb, wm); b.append(wr);
  b.append(saveBar(() => cfgSave({booster: bo})));

  // tools
  [d, b] = section("tools", sl("tools") + " (" + S.tools.length + ")"); root.append(d);
  const enabled = new Set(es.enabled_tools && es.enabled_tools.length ? es.enabled_tools : S.tools.map((t) => t.name));
  const tp = Object.assign({}, es.tool_policy || {});
  const lv = [["", sl("l_default")], ["ask", sl("l_ask")], ["allow", sl("l_allow")], ["deny", sl("l_deny")]];
  (S.groups || []).forEach((g) => {
    const list = S.tools.filter((t) => t.group === g);
    if (!list.length) return;
    const gd = el("details", "tgroup"); gd.open = false;
    gd.append(el("summary", "", sl("g_" + g) + " (" + list.length + ")"));
    const bar = el("div", "row");
    const on = el("button", "mini", sl("all_on")), off = el("button", "mini ghost", sl("all_off"));
    const rows = [];
    on.onclick = () => rows.forEach((r) => (r.c.checked = true, enabled.add(r.n)));
    off.onclick = () => rows.forEach((r) => (r.c.checked = false, enabled.delete(r.n)));
    bar.append(on, off); gd.append(bar);
    list.forEach((t) => {
      const r = el("div", "trow"); r.dataset.k = (t.name + " " + t.ar_name + " " + t.ar_desc + " " + t.description + " " + g).toLowerCase();
      const c = el("input"); c.type = "checkbox"; c.checked = enabled.has(t.name);
      c.onchange = () => (c.checked ? enabled.add(t.name) : enabled.delete(t.name));
      rows.push({c, n: t.name});
      const nm = el("div", "tname"); nm.append(el("b", "", S.config.language === "ar" ? t.ar_name : t.name), el("span", "muted", S.config.language === "ar" ? t.ar_desc : t.description));
      const meta = el("div", "tmeta"); meta.append(el("code", "", t.name), el("span", "rchip " + t.risk, tr("risk_" + t.risk)));
      const s = sel(lv, tp[t.name] || "", (v) => (v ? (tp[t.name] = v) : delete tp[t.name]));
      r.append(c, nm, meta, s); gd.append(r);
    });
    b.append(gd);
  });
  b.append(saveBar(async () => {
    const all = enabled.size === S.tools.length;
    await api("/api/env/settings", {name: env, settings: {enabled_tools: all ? [] : [...enabled], tool_policy: tp}});
  }));

  // environments and approvals
  [d, b] = section("envs", sl("envs")); root.append(d);
  const pol = Object.assign({read: "allow", write: "ask", exec: "ask", net: "allow"}, es.policy || {});
  const pl = [["ask", sl("l_ask")], ["allow", sl("l_allow")], ["deny", sl("l_deny")]];
  ["read", "write", "exec", "net"].forEach((r) => b.append(field(sl("p_" + r), sel(pl, pol[r], (v) => (pol[r] = v)), "policy permission " + r)));
  let steps = es.max_steps ?? 8;
  b.append(field(sl("steps"), num(steps, (v) => (steps = +v)), "steps"));
  const aa = es.always_allow || [], al = el("div", "chips");
  const drawAA = () => { al.innerHTML = ""; if (!aa.length) al.append(el("span", "muted", sl("none"))); aa.forEach((n, i) => { const c = el("button", "mini ghost", n + " ✕"); c.title = sl("remove"); c.onclick = () => { aa.splice(i, 1); drawAA(); }; al.append(c); }); };
  drawAA(); b.append(field(sl("always"), al, "always approvals"));
  b.append(saveBar(() => api("/api/env/settings", {name: env, settings: {policy: pol, max_steps: steps, always_allow: aa}})));

  // memory
  let st = {envs: [], home: "", total_kb: 0};
  try { st = await api("/api/storage"); } catch (e) { /* ignore */ }
  [d, b] = section("memory", sl("memory")); root.append(d);
  const me = st.envs.find((x) => x.name === env) || {};
  b.append(el("p", "muted", `${sl("facts")}: ${me.memory ?? 0} · ${sl("notes")}: ${me.notes ?? 0} · ${sl("messages")}: ${me.messages ?? 0}`));
  const cr = el("div", "row");
  [["memory", "clear_memory"], ["notes", "clear_notes"], ["history", "clear_history"], ["schedules", "clear_sched"]].forEach(([what, k]) => {
    const bt = el("button", "ghost", sl(k)); let armed = false;
    bt.onclick = async () => { if (!armed) { armed = true; bt.textContent = sl("sure"); setTimeout(() => { armed = false; bt.textContent = sl(k); }, 3000); return; } await api("/api/env/memory/clear", {name: env, what}); bt.textContent = sl("done"); armed = false; };
    cr.append(bt);
  });
  b.append(cr);

  // storage
  [d, b] = section("storage", sl("storage")); root.append(d);
  const p = el("p", "muted"); p.dir = "ltr"; p.textContent = `${sl("path")}: ${st.home}`; b.append(p);
  b.append(el("p", "", `${sl("total")}: ${(st.total_kb / 1024).toFixed(1)} MB`));
  st.envs.forEach((x) => b.append(el("div", "trow", `${x.name}: ${sl("files")} ${(x.files_kb / 1024).toFixed(1)} MB · db ${x.db_kb} KB · ${x.messages ?? 0} ${sl("messages")}`)));

  // advanced
  [d, b] = section("advanced", sl("advanced")); root.append(d);
  const provs = [["", sl("auto")]].concat(Object.keys(cfg.providers).map((n) => [n, n]));
  let pv = es.provider || "", pm = es.model || "", sp = es.system_prompt || "";
  b.append(field(sl("pin_provider"), sel(provs, pv, (v) => (pv = v)), "provider"));
  const mi = el("input"); mi.dir = "ltr"; mi.value = pm; mi.oninput = () => (pm = mi.value);
  b.append(field(sl("pin_model"), mi, "model"));
  const ta = el("textarea"); ta.rows = 3; ta.value = sp; ta.oninput = () => (sp = ta.value);
  b.append(field(sl("sysprompt"), ta, "system prompt"));
  b.append(saveBar(() => api("/api/env/settings", {name: env, settings: {provider: pv, model: pm, system_prompt: sp}})));
  const rs = el("button", "ghost", sl("reset")); let arm = false;
  rs.onclick = async () => { if (!arm) { arm = true; rs.textContent = sl("sure"); return; } await api("/api/config/reset", {}); await loadState(); };
  b.append(rs, el("p", "muted", `${sl("version")}: ${S.version}`));

  const q = $("setsearch"); q.placeholder = sl("search");
  q.oninput = filterSettings; filterSettings();
}

function filterSettings() {
  const q = ($("setsearch").value || "").trim().toLowerCase();
  document.querySelectorAll("#sets .sec").forEach((sec) => {
    let any = !q;
    sec.querySelectorAll(".fld,.chk,.trow,.tgroup").forEach((n) => {
      if (n.classList.contains("tgroup")) return;
      const hit = !q || (n.dataset.k || "").includes(q);
      n.hidden = !hit; if (hit && q) any = true;
    });
    sec.querySelectorAll(".tgroup").forEach((g) => { const h = [...g.querySelectorAll(".trow")].some((r) => !r.hidden); g.hidden = !!q && !h; if (q && h) g.open = true; });
    if (q && (sec.querySelector("summary").textContent.toLowerCase().includes(q))) { any = true; sec.querySelectorAll("[hidden]").forEach((n) => (n.hidden = false)); }
    sec.hidden = !any; if (q && any) sec.open = true;
  });
}

function applyUi(ui) {
  const r = document.documentElement;
  r.style.fontSize = ui.font === "xl" ? "19px" : ui.font === "large" ? "17px" : "";
  r.classList.toggle("compact", !!ui.compact);
}
document.addEventListener("DOMContentLoaded", () => {});
window.buildSettings = buildSettings;
window.addEventListener("load", () => { try { applyUi((S.config && S.config.ui) || {}); } catch (e) { /* ignore */ } });
