// Drives headless Chrome over CDP (Node 22 built-in WebSocket) against Aura + Sanad. Usage: node cdp_test.js OUTDIR TOKENFILE
const fs = require('fs');
const [OUT, TOKFILE] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  let list;
  for (let i = 0; i < 40; i++) { try { list = await (await fetch('http://127.0.0.1:9333/json')).json(); break; } catch (e) { await sleep(250); } }
  const ws = new WebSocket(list.find((t) => t.type === 'page').webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pend = {};
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pend[d.id]) { pend[d.id](d); delete pend[d.id]; } };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend[i] = r; ws.send(JSON.stringify({id: i, method, params})); });
  const ev = async (expr) => { const r = await send('Runtime.evaluate', {expression: expr, awaitPromise: true, returnByValue: true}); if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 300)); return r.result.result.value; };
  const shot = async (name) => { const r = await send('Page.captureScreenshot', {format: 'png'}); fs.writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data, 'base64')); };
  const results = [];
  const check = (n, ok, note = '') => { results.push({step: n, ok: !!ok, note}); console.log((ok ? 'PASS ' : 'FAIL ') + n, note); };
  await send('Page.enable'); await send('Emulation.setDeviceMetricsOverride', {width: 1100, height: 760, deviceScaleFactor: 1, mobile: false});
  await send('Page.navigate', {url: 'http://127.0.0.1:8901/'});
  await sleep(4000);
  check('Aura loads with Sanad button', await ev("!!document.getElementById('sanadBtn')"));
  await ev('sanadOpen()'); await sleep(800);
  await shot('1-connect-panel-before-token');
  const tok = fs.readFileSync(TOKFILE, 'utf8').trim();
  await ev(`(function(){var e=document.getElementById('sanadTok');e.value=${JSON.stringify(tok)};e.dispatchEvent(new Event('input'));})()`);
  await sleep(1500);
  const opts = await ev("Array.from(document.querySelectorAll('#sanadEnv option')).map(o=>o.value).join(',')");
  check('token accepted, environments listed', opts.includes('sanad:'), opts);
  await ev("document.getElementById('sanadEnv').value='sanad:عمل'"); await shot('2-connect-panel-token');
  await ev("document.getElementById('sanadGo').click()"); await sleep(500);
  check('provider switched to custom/Sanad', await ev("localStorage.getItem('aiProvider')==='custom' && localStorage.getItem('customModel')==='sanad:عمل'"));
  // 1) plain question
  await ev("document.getElementById('input').value='hello'; setTimeout(send,0); 0"); await sleep(3500);
  let txt = await ev("document.getElementById('chat').innerText");
  check('answer from Sanad shown in Aura chat', txt.includes('نموذج تجريبي'), txt.slice(-80));
  // 2) tool that needs permission -> approval card inside Aura
  await ev("document.getElementById('input').value='run-shell'; setTimeout(send,0); 0");
  let card = false;
  for (let i = 0; i < 20 && !card; i++) { await sleep(500); card = await ev("document.getElementById('sanadAp').style.display==='block'"); }
  check('approval card appears inside Aura', card);
  await shot('3-approval-card-in-aura');
  await ev("document.querySelector('#sanadAp button').click()");
  let done = false;
  for (let i = 0; i < 20 && !done; i++) { await sleep(500); txt = await ev("document.getElementById('chat').innerText"); done = txt.includes('shell-ok'); }
  check('tool ran after approval, result in Aura chat', done);
  await shot('4-answer-after-approval');
  // 3) deny path
  await ev("document.getElementById('input').value='write-file'; setTimeout(send,0); 0");
  card = false;
  for (let i = 0; i < 20 && !card; i++) { await sleep(500); card = await ev("document.getElementById('sanadAp').style.display==='block'"); }
  await ev("document.querySelectorAll('#sanadAp button')[2].click()"); await sleep(3000);
  txt = await ev("document.getElementById('chat').innerText");
  check('deny is respected', card && txt.includes('رفض'), txt.slice(-60));
  fs.writeFileSync(`${OUT}/aura-link-report.json`, JSON.stringify(results, null, 2));
  ws.close(); process.exit(results.every((r) => r.ok) ? 0 : 1);
})().catch((e) => { console.error(e); process.exit(2); });
