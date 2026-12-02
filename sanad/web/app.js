"use strict";
const $ = (id) => document.getElementById(id);
let S = {}, L = {}, env = localStorage.getItem("env") || "default", busy = false;

async function api(path, body) {
  const opt = body === undefined ? {} : {method: "POST", headers: {"X-Sanad": "1", "Content-Type": "application/json"}, body: JSON.stringify(body)};
  const r = await fetch(path, opt);
  return r.json();
}
const tr = (k) => L[k] || k;

function applyLang() {
  const lang = S.config.language;
  const meta = S.languages.find((x) => x.code === lang) || {dir: "ltr"};
  document.documentElement.lang = lang;
  document.documentElement.dir = meta.dir;
  document.querySelectorAll("[data-i]").forEach((e) => (e.textContent = tr(e.dataset.i)));
  $("appname").textContent = tr("app_name");
  $("msg").placeholder = tr("placeholder");
  $("newname").placeholder = tr("env_name");
  document.querySelectorAll(".tab").forEach((b) => (b.textContent = tr({chat: "chat", env: "environments", tools: "tools", settings: "settings", guide: "guide"}[b.dataset.tab])));
}

function add(cls, text) {
  const d = document.createElement("div");
  d.className = "m " + cls;
  d.textContent = text;
  $("log").appendChild(d);
  $("log").scrollTop = 1e9;
  return d;
}

async function loadState() {
  S = await api("/api/state");
  L = await api("/api/i18n?lang=" + S.config.language);
  if (!S.envs.includes(env)) env = S.envs[0] || "default";
  applyLang();
  $("ram").textContent = S.ram_mb;
  const el = $("envlist"); el.innerHTML = "";
  S.envs.forEach((n) => { const b = document.createElement("button"); b.className = "envitem" + (n === env ? " on" : ""); b.textContent = n; b.onclick = () => { env = n; closeDrawer(); loadState().then(loadEnv); }; el.appendChild(b); });
  $("lang").innerHTML = "";
  S.languages.forEach((l) => { const o = new Option(l.name, l.code); o.selected = l.code === S.config.language; $("lang").add(o); });
  $("prov").innerHTML = "";
  Object.keys(S.config.providers).forEach((p) => { const o = new Option(p, p); o.selected = p === S.config.provider; $("prov").add(o); });
  fillProv();
  const gb = $("guidebody"); gb.innerHTML = "";
  [1, 2, 3, 4, 5, 6].forEach((n) => { const w = document.createElement("div"); w.className = "gcard"; const t = document.createElement("b"); t.textContent = tr("g" + n + "_t"); const p = document.createElement("p"); p.textContent = tr("g" + n); w.append(t, p); gb.appendChild(w); });
  const tl = $("toollist"); tl.innerHTML = "";
  S.tools.forEach((t) => {
    const r = document.createElement("div"); r.className = "tl";
    [t.name, tr("risk_" + t.risk), t.description].forEach((x) => { const s = document.createElement("span"); s.textContent = x; r.appendChild(s); });
    tl.appendChild(r);
  });
}

function fillProv() {
  const p = S.config.providers[$("prov").value] || {};
  $("burl").value = p.base_url || ""; $("model").value = p.model || ""; $("key").value = "";
  $("keyflag").textContent = p.has_key ? tr("key_saved") : "";
}

async function loadEnv() {
  localStorage.setItem("env", env);
  const e = await api("/api/env?env=" + encodeURIComponent(env));
  $("sysprompt").value = e.settings.system_prompt || "";
  const pol = $("policy"); pol.innerHTML = "";
  ["read", "write", "exec", "net"].forEach((r) => {
    const w = document.createElement("div"), l = document.createElement("label"), s = document.createElement("select");
    l.textContent = tr("risk_" + r); s.dataset.risk = r;
    ["ask", "allow", "deny"].forEach((m) => { const o = new Option(tr(m), m); o.selected = e.settings.policy[r] === m; s.add(o); });
    w.append(l, s); pol.appendChild(w);
  });
  const fill = (id, arr) => { const u = $(id); u.innerHTML = ""; (arr.length ? arr : [tr("empty")]).forEach((x) => { const li = document.createElement("li"); li.textContent = x; u.appendChild(li); }); };
  fill("files", e.files); fill("notes", e.notes.map((n) => n.title)); fill("mem", e.memory.map((m) => m.fact));
  fill("sched", e.schedules.map((s) => tr("schedules") + " " + s.every_min + "m: " + s.prompt));
  const h = await api("/api/history?env=" + encodeURIComponent(env));
  $("log").innerHTML = "";
  if (!h.length) {
    const w = document.createElement("div"); w.id = "welcome";
    const a = document.createElement("h1"); a.textContent = tr("welcome_h1");
    const b = document.createElement("h2"); b.textContent = tr("welcome_h2");
    w.append(a, b);
    ["chip1", "chip2", "chip3"].forEach((k) => { const c = document.createElement("button"); c.className = "chip"; c.textContent = tr(k); c.onclick = () => { $("msg").value = c.textContent; $("msg").focus(); }; w.appendChild(c); });
    $("log").appendChild(w);
  }
  h.forEach((m) => add(m.role === "user" ? "user" : "bot", m.content));
}

async function send(e) {
  e.preventDefault();
  const text = $("msg").value.trim();
  if (!text || busy) return;
  busy = true; $("send").disabled = true; $("msg").value = "";
  const wl = $("welcome"); if (wl) wl.remove();
  add("user", text);
  const wait = add("think", tr("thinking"));
  try {
    const resp = await fetch("/api/chat/stream", {method: "POST", headers: {"X-Sanad": "1", "Content-Type": "application/json"}, body: JSON.stringify({env, text, lang: S.config.language})});
    const rd = resp.body.getReader(), dec = new TextDecoder();
    let buf = "", bot = null;
    for (;;) {
      const {value, done} = await rd.read();
      if (done) break;
      buf += dec.decode(value, {stream: true});
      let i;
      while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.kind === "token") { wait.remove(); if (!bot) bot = add("bot", ""); bot.textContent += ev.text; $("log").scrollTop = 1e9; }
        else if (ev.kind === "tool") { wait.remove(); bot = null; add("tool", tr("tool_used") + ": " + ev.name + " " + JSON.stringify(ev.args).slice(0, 160)); }
        else if (ev.kind === "done") { wait.remove(); if (!bot) add("bot", ev.answer || ""); if (ev.ram_mb) $("ram").textContent = ev.ram_mb; }
      }
    }
  } catch (err) { wait.textContent = String(err); }
  busy = false; $("send").disabled = false;
}

async function pollPending() {
  try {
    const items = await api("/api/pending");
    const box = $("approvals");
    const ids = items.map((i) => i.id).join(",");
    if (box.dataset.ids === ids) return;
    box.dataset.ids = ids; box.innerHTML = "";
    items.forEach((i) => {
      const d = document.createElement("div"); d.className = "ap";
      const t = document.createElement("b"); t.textContent = tr("approve_title") + ": " + i.tool + " (" + tr("risk_" + i.risk) + ")";
      const c = document.createElement("code"); c.textContent = JSON.stringify(i.args, null, 1);
      d.append(t, c);
      [["once", "allow_once"], ["always", "allow_always"], ["deny", "deny"]].forEach(([a, k]) => {
        const b = document.createElement("button"); b.textContent = tr(k); if (a === "deny") b.className = "ghost";
        b.onclick = async () => { await api("/api/approve", {id: i.id, answer: a}); d.remove(); };
        d.appendChild(b);
      });
      box.appendChild(d);
    });
  } catch (e) {}
}

document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("on", x === b));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("on", p.id === "p-" + b.dataset.tab));
  if (b.dataset.tab === "env") loadEnv();
}));
$("form").onsubmit = send;
$("msg").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) $("form").requestSubmit(); };
function openDrawer() { $("drawer").classList.add("open"); $("drawerBg").style.display = "block"; }
function closeDrawer() { $("drawer").classList.remove("open"); $("drawerBg").style.display = "none"; }
function goTab(t) { document.querySelector('.tab[data-tab="' + t + '"]').click(); }
$("menu").onclick = openDrawer; $("drawerBg").onclick = closeDrawer;
$("gear").onclick = () => goTab("settings");
$("newenvbtn").onclick = () => { closeDrawer(); goTab("env"); $("newname").focus(); };
$("clear").onclick = async () => { await api("/api/env/clear", {name: env}); loadEnv(); };
$("mk").onclick = async () => { const n = $("newname").value.trim(); if (!n) return; const r = await api("/api/env/create", {name: n}); env = r.name || env; $("newname").value = ""; await loadState(); loadEnv(); };
$("rm").onclick = async () => { if (S.envs.length < 2) return; await api("/api/env/delete", {name: env}); env = ""; await loadState(); loadEnv(); };
$("saveenv").onclick = async () => {
  const policy = {}; document.querySelectorAll("#policy select").forEach((s) => (policy[s.dataset.risk] = s.value));
  await api("/api/env/settings", {name: env, settings: {system_prompt: $("sysprompt").value, policy}});
  $("envmsg").textContent = tr("saved");
};
$("lang").onchange = async () => { await api("/api/config", {language: $("lang").value}); await loadState(); loadEnv(); };
$("prov").onchange = fillProv;
$("savecfg").onclick = async () => {
  const p = $("prov").value;
  await api("/api/config", {provider: p, providers: {[p]: {base_url: $("burl").value, model: $("model").value, api_key: $("key").value}}});
  await loadState(); $("cfgmsg").textContent = tr("saved");
};
(async () => {
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get("env")) env = h.get("env");
  if (h.get("lang")) await api("/api/config", {language: h.get("lang")});
  await loadState(); await loadEnv(); setInterval(pollPending, 800);
  const tab = h.get("tab");
  if (tab) document.querySelector('.tab[data-tab="' + tab + '"]').click();
})();
