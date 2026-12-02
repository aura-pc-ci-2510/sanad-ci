"""Language system: JSON files in sanad/i18n. Add a file to add a language."""
import json
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "i18n"
RTL = {"ar", "fa", "ur", "he"}


def languages():
    out = []
    for f in sorted(DIR.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        out.append({"code": f.stem, "name": data.get("_name", f.stem),
                    "dir": "rtl" if f.stem in RTL else "ltr"})
    return out


def load(code: str) -> dict:
    f = DIR / f"{code}.json"
    if not f.exists():
        f = DIR / "en.json"
    return json.loads(f.read_text(encoding="utf-8"))


def t(code: str, key: str, **kw) -> str:
    s = load(code).get(key) or load("en").get(key) or key
    return s.format(**kw) if kw else s
