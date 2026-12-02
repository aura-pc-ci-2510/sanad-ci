# Aura on top of Sanad (Aura keeps its UI, Sanad is the brain)

How it works
- Sanad runs locally: `python -m sanad` (127.0.0.1:8765). On first start it creates a pairing token file (path printed, `~/.sanad/token`).
- Sanad exposes an OpenAI-compatible endpoint: `POST /v1/chat/completions`, `GET /v1/models`. Model name `sanad` = active environment, `sanad:<environment>` = that environment. Needs `Authorization: Bearer <token>`.
- Aura already has a "custom server" provider. `sanadlink.js` points it at Sanad, adds the token header, lifts Aura's 20 s request limit for Sanad only, and shows Sanad's permission questions as a card inside Aura (once / always / deny).
- Sanad runs its own tools, memory and environments. Aura's own tool list and history are ignored for these requests. Tool steps appear as quote lines in the answer.
- Security: other web pages cannot call Sanad (host check, token required for any other origin, CORS only for `app://aura` and localhost; add more with env var `SANAD_ORIGINS`).

Exact steps
1. Copy this folder next to the Aura repo, then: `python aura-adapter/apply_to_aura.py <path-to-aura-pc>`
   (copies `sanadlink.js` into `aura-pc-web/`, adds one `<script src="sanadlink.js">` after `pc.js` in `index.html`, adds the file to the list in `sw.js`).
2. Desktop app: `sh desktop/sync_app.sh <path-to-aura-pc-web>` again, rebuild or run Electron as usual.
3. Start Sanad, copy the token from the file it names.
4. In Aura press the new "سند" button, paste the token, choose the environment, press "ربط". "فصل" goes back to the previous provider.
5. In Sanad's own settings set the real model (Ollama or Gemini key). The key lives in Sanad, not in Aura.

Test (Linux, headless Chrome driven over DevTools protocol, mock model): `sh aura-adapter/test/run_aura_link.sh <patched-aura-pc> <outdir>`

Known Aura issue found: `provfix.js` wraps `chatOAI` as `function(pv,sys,msgs)` and drops the 4th argument (the key), so Aura's custom-server key never reaches the request. `sanadlink.js` works around it for Sanad only. A one-line upstream fix: pass `key` through in that wrapper.
