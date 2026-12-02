"""Tiny OpenAI-compatible fake model for tests (no network, no keys)."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLAN = [  # (keyword in last user message, tool, args)
    ("write-file", "fs_write", {"path": "hello.txt", "content": "مرحبا من سند"}),
    ("run-shell", "shell_run", {"command": "echo shell-ok"}),
    ("make-doc", "word_write", {"path": "تقرير.docx", "markdown": "# تقرير\n- بند أول\n- بند ثان\nنص عادي with English"}),
    ("save-note", "note_add", {"title": "فكرة", "body": "اختبار الملاحظات"}),
    ("remember-me", "remember", {"fact": "اسمي فتحي"}),
    ("add-schedule", "schedule_add", {"prompt": "now", "every_minutes": 1}),
    ("do-math", "calc", {"expression": "12*(3+4)"}),
]


HITS = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            ids = ["models/gemini-3.0-flash-lite", "models/gemini-2.5-pro", "models/gemini-3.0-flash-preview-05",
                   "models/gemini-2.9-flash", "models/gemini-2.9-flash-image", "models/text-embedding-9", "models/gemini-3.1-flash-live"]
            out = json.dumps({"data": [{"id": i} for i in ids]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m = body.get("model")
        if m in ("flaky-model", "down-model", "limit-model"):
            n = HITS[m] = HITS.get(m, 0) + 1
            if m == "down-model" or (m == "flaky-model" and n <= 2) or (m == "limit-model" and n <= 1):
                code = 429 if m == "limit-model" else 503
                out = b'{"error":{"message":"overloaded"}}'
                self.send_response(code)
                if code == 429:
                    self.send_header("Retry-After", "0")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
        if body.get("model") == "gone-model":
            out = b'{"error":{"code":404,"message":"models/gone-model is no longer available to new users"}}'
            self.send_response(404)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        msgs = body["messages"]
        last = msgs[-1]
        if last["role"] == "tool":
            msg = {"role": "assistant", "content": "تم. النتيجة: " + last["content"][:80]}
        else:
            text = last.get("content", "")
            msg = {"role": "assistant", "content": "مرحبا! أنا نموذج تجريبي."}
            for kw, tool, args in PLAN:
                if kw in text:
                    msg = {"role": "assistant", "content": "", "tool_calls": [
                        {"id": "c1", "type": "function", "function": {"name": tool, "arguments": json.dumps(args, ensure_ascii=False)}}]}
                    break
        if body.get("stream"):
            chunks = []
            for i, tc in enumerate(msg.get("tool_calls") or []):
                a = tc["function"]["arguments"]
                chunks.append({"tool_calls": [{"index": i, "id": tc["id"], "function": {"name": tc["function"]["name"], "arguments": a[:5]}}]})
                chunks.append({"tool_calls": [{"index": i, "function": {"arguments": a[5:]}}]})
            words = (msg.get("content") or "").split(" ")
            for j, w in enumerate(words):
                if w:
                    chunks.append({"content": w + (" " if j < len(words) - 1 else "")})
            data = "".join("data: " + json.dumps({"choices": [{"delta": c}]}) + "\n\n" for c in chunks) + "data: [DONE]\n\n"
            out = data.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        out = json.dumps({"choices": [{"message": msg}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8799
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
