"""Minimal Chrome DevTools client (stdlib only): a true phone-width viewport, JS evaluation, screenshots.
Headless Chrome on Windows will not make its window narrower than about 500 px, so --window-size
is not enough; Emulation.setDeviceMetricsOverride gives a real 390 px layout viewport."""
import base64
import json
import os
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request


class WS:
    def __init__(self, url):
        host, port, path = url[5:].split("/", 1)[0].rsplit(":", 1)[0], int(url[5:].split("/", 1)[0].rsplit(":", 1)[1]), "/" + url[5:].split("/", 1)[1]
        self.s = socket.create_connection((host, port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(1)
        self.n = 0

    def send(self, obj):
        data = json.dumps(obj).encode()
        hdr = bytearray([0x81])
        ln = len(data)
        if ln < 126:
            hdr.append(0x80 | ln)
        elif ln < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", ln)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", ln)
        mask = os.urandom(4)
        self.s.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise ConnectionError("closed")
            b += c
        return b

    def recv(self):
        msg = b""
        while True:
            b1, b2 = self._read(2)
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._read(8))[0]
            msg += self._read(ln)
            if b1 & 0x80:
                return json.loads(msg.decode("utf-8", "replace"))

    def call(self, method, **params):
        self.n += 1
        i = self.n
        self.send({"id": i, "method": method, "params": params})
        while True:
            r = self.recv()
            if r.get("id") == i:
                if "error" in r:
                    raise RuntimeError(r["error"])
                return r.get("result", {})


class Phone:
    def __init__(self, chrome, port=9333):
        self.p = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-sandbox", f"--remote-debugging-port={port}",
                                   f"--user-data-dir={tempfile.mkdtemp()}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                pages = [t for t in tabs if t.get("type") == "page"]
                if pages:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        self.ws = WS(pages[0]["webSocketDebuggerUrl"])
        self.ws.call("Page.enable")

    def open(self, url, w=390, h=780, wait=2.0):
        self.ws.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=True)
        self.ws.call("Page.navigate", url="about:blank")
        self.ws.call("Page.navigate", url=url)
        time.sleep(wait)

    def js(self, expr):
        r = self.ws.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    def shot(self, path):
        d = self.ws.call("Page.captureScreenshot", format="png")["data"]
        open(path, "wb").write(base64.b64decode(d))

    def close(self):
        try:
            self.p.terminate()
        except Exception:
            pass


MEASURE = """(() => {
  const w = window.innerWidth, out = {w, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth, bad: []};
  document.querySelectorAll('body *').forEach((e) => {
    if (e.closest('#drawer') || e.closest('#drawerBg')) return;
    const r = e.getBoundingClientRect();
    if (r.width && r.height && (r.right > w + 1 || r.left < -1)) out.bad.push((e.id || e.className || e.tagName) + ':' + Math.round(r.left) + '..' + Math.round(r.right));
  });
  out.bad = out.bad.slice(0, 6);
  return out;
})()"""
