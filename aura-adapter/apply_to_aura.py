"""Wire Sanad into an Aura checkout. Usage: python apply_to_aura.py /path/to/aura-pc
Changes only: copies sanadlink.js into aura-pc-web/, adds one <script> tag after pc.js in index.html,
and adds the file to the service-worker list in sw.js. Safe to run twice."""
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "aura-pc-web"
shutil.copy(Path(__file__).with_name("sanadlink.js"), root / "sanadlink.js")
for name, old, new in (
    ("index.html", '<script src="pc.js"></script>', '<script src="pc.js"></script>\n<script src="sanadlink.js"></script>'),
    ("sw.js", "'./pc.js',", "'./pc.js', './sanadlink.js',"),
):
    f = root / name
    s = f.read_text(encoding="utf-8")
    if "sanadlink.js" not in s:
        if old not in s:
            sys.exit(f"anchor not found in {name}")
        f.write_text(s.replace(old, new, 1), encoding="utf-8")
print("done. Desktop app: run desktop/sync_app.sh again so app/ gets sanadlink.js")
