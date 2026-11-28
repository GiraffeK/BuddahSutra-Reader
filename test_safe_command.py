import subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

run(["node", "--check", "frontend/app.js"])
run([sys.executable, "-m", "py_compile", "backend/main.py"])
run([
    "git", "add",
    "backend/main.py",
    "frontend/app.js",
    "frontend/styles.css",
    "frontend/index.html",
    "development-log.md",
    "test_safe_command.py",
])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "feat(sidebar): add In-Stock Sutras section, rename badges to 雲端/已入庫, and allow deleting local sutras back to cloud"])
run(["git", "push", "origin", "main"])
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
