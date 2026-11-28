import json, subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

# 1. Validate index JSON & JS syntax
with open("frontend/data/cbeta_commentaries_index.json", "r", encoding="utf-8") as f:
    idx = json.load(f)
assert idx["count"] == len(idx["items"]) and idx["count"] >= 900
print(f"cbeta_commentaries_index.json OK: {idx['count']} commentaries")
run(["node", "--check", "frontend/app.js"])

# 2. Commit & push
run([
    "git", "add",
    "frontend/data/cbeta_commentaries_index.json",
    "frontend/app.js",
    "frontend/index.html",
    "development-log.md",
    "test_safe_command.py",
])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "feat(commentaries): auto-discover commentaries for any unbundled sutra via 999-work CBETA index (zero CORS)"])
run(["git", "push", "origin", "main"])

# 3. Deploy Firebase Hosting
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
