import json, subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

# 1. Validate JSON & JS syntax
with open("frontend/data/bopomofo_dict.json", "r", encoding="utf-8") as f:
    d = json.load(f)
assert d["char_count"] > 20000 and d["phrase_count"] >= 80
print(f"bopomofo_dict.json OK: chars={d['char_count']}, phrases={d['phrase_count']}, rare={d['rare_count']}")
run(["node", "--check", "frontend/app.js"])

# 2. Verify branch & commit + push feat/bopomofo-ruby
branch = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
if branch != "feat/bopomofo-ruby":
    print(f"ERROR: expected feat/bopomofo-ruby, got {branch}")
    sys.exit(1)

run([
    "git", "add",
    "frontend/data/bopomofo_dict.json",
    "frontend/index.html",
    "frontend/styles.css",
    "frontend/app.js",
    "development-log.md",
    "test_safe_command.py",
])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "feat(bopomofo): add 3-mode sutra Bopomofo ruby toggle (off / rare+polyphone / all) with 26k Taiwan dict"])
run(["git", "push", "-u", "origin", "feat/bopomofo-ruby"])

# 3. Deploy Firebase Hosting Preview Channel (live production stays untouched)
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "hosting:channel:deploy", "bopomofo-preview",
    "--expires", "14d",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
