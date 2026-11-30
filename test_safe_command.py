import subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

run(["node", "--check", "frontend/app.js"])

# 1. Commit log on feat/bopomofo-ruby
run(["git", "add", "development-log.md", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "docs: record Session 92 bopomofo merge and production deploy"])

# 2. Switch to main, merge --no-ff, push origin/main (auto-deploys GitHub Pages)
run(["git", "checkout", "main"])
run(["git", "merge", "--no-ff", "feat/bopomofo-ruby", "-m", "merge: integrate feat/bopomofo-ruby (right-side vertical Bopomofo 3-mode toggle)"])
run(["git", "push", "origin", "main"])

# 3. Clean up merged short-lived branch (local + remote)
run(["git", "branch", "-D", "feat/bopomofo-ruby"])
run(["git", "push", "origin", "--delete", "feat/bopomofo-ruby"])

# 4. Deploy Firebase Hosting live site
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])

run(["git", "branch", "--show-current"])
run(["git", "log", "-n", "3", "--oneline"])
print("ALL DONE")
