import json, subprocess, sys
from pathlib import Path

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

# Clean non-polyphone entries (比丘 / 比丘尼) from bopomofo_dict.json
p = Path("frontend/data/bopomofo_dict.json")
data = json.loads(p.read_text(encoding="utf-8"))
for k in ["比丘", "比丘尼"]:
    data["phrases"].pop(k, None)
data["phrase_count"] = len(data["phrases"])
p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"bopomofo_dict.json OK: phrases={data['phrase_count']}")

run(["node", "--check", "frontend/app.js"])
run(["git", "add", "frontend/data/bopomofo_dict.json", "frontend/app.js", "frontend/styles.css", "frontend/index.html", "development-log.md", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "ui(bopomofo): switch to Taiwan right-side vertical Bopomofo and mark only actual polyphone/rare chars in rare mode"])
run(["git", "push", "origin", "feat/bopomofo-ruby"])
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "hosting:channel:deploy", "bopomofo-preview",
    "--expires", "14d",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
