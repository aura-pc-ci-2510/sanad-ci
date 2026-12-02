import html
import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from ..core.registry import tool

UA = {"User-Agent": "Mozilla/5.0 (Sanad agent)"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, a):
        if tag in ("script", "style", "noscript"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr"):
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def _get(url, timeout=20):
    if not url.startswith(("http://", "https://")):
        raise ValueError("only http(s) urls")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(2_000_000)
        ct = r.headers.get_content_charset() or "utf-8"
    return raw.decode(ct, "replace")


@tool("web_fetch", "Fetch a web page and return its readable text", "net",
      {"url": {"type": "string"}}, ["url"])
def web_fetch(ctx, url):
    p = _Text()
    p.feed(_get(url))
    return re.sub(r"\n\s*\n+", "\n", "".join(p.out)).strip()[:8000]


@tool("web_search", "Search the web (DuckDuckGo); returns titles and links", "net",
      {"query": {"type": "string"}}, ["query"])
def web_search(ctx, query):
    page = _get("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query))
    res = []
    for m in re.finditer(r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        link = m.group(1)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        link = q.get("uddg", [link])[0]
        res.append(f"- {html.unescape(re.sub('<.*?>', '', m.group(2)))}\n  {link}")
        if len(res) >= 8:
            break
    return "\n".join(res) or "no results"
