#!/bin/sh
# Usage: run_aura_link.sh /path/to/patched/aura-pc  OUTDIR   (needs google-chrome, node 22, python3)
AURA="$1"; OUT="$2"; mkdir -p "$OUT"; H=$(mktemp -d); ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export SANAD_HOME="$H" PYTHONPATH="$ROOT" PYTHONIOENCODING=utf-8
python3 "$ROOT/tests/mock_llm.py" 8799 & M=$!
python3 -m sanad --port 8765 --no-scheduler & S=$!
(cd "$AURA/aura-pc-web" && python3 -m http.server 8901 >/dev/null 2>&1) & W=$!
sleep 2
python3 - <<PY
import json,urllib.request
def post(p,b): urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8765"+p,data=json.dumps(b).encode(),headers={"X-Sanad":"1","Content-Type":"application/json"})).read()
post("/api/config",{"provider":"custom","providers":{"custom":{"base_url":"http://127.0.0.1:8799/v1","model":"mock"}}})
post("/api/env/create",{"name":"عمل"})
PY
google-chrome --headless=new --no-sandbox --disable-gpu --remote-debugging-port=9333 --user-data-dir="$H/chrome" about:blank >/dev/null 2>&1 & C=$!
node ${CDP:-"$(dirname "$0")/cdp_test.js"} "$OUT" "$H/token"; RC=$?
kill $C $W $S $M 2>/dev/null; exit $RC
