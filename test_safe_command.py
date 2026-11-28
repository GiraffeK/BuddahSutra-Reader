import json, subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

# 1. Validate both masters_registry.json & app.js
for p in ["translation_kb/commentaries/masters_registry.json", "frontend/data/masters_registry.json"]:
    with open(p, "r", encoding="utf-8") as f:
        d = json.load(f)
    tanjing = [m for m in d["masters"] if m.get("sutra_id") == "T48n2008"]
    assert len(tanjing) == 3, f"expected 3 T48n2008 masters in {p}, got {len(tanjing)}"
    print(f"{p} OK: total={len(d['masters'])}, T48n2008={len(tanjing)}")

run(["node", "--check", "frontend/app.js"])

# 2. Commit & push
run([
    "git", "add",
    "translation_kb/commentaries/masters_registry.json",
    "frontend/data/masters_registry.json",
    "frontend/app.js",
    "frontend/index.html",
    "development-log.md",
    "test_safe_command.py",
])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "feat(commentaries): add 3 verified CBETA commentaries for Platform Sutra (T48n2008)"])
run(["git", "push", "origin", "main"])

# 3. Deploy Firebase Hosting
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
