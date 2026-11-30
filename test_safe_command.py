import subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

run(["git", "add", ".github/workflows/deploy-pages.yml", "development-log.md", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "ci(pages): split build/deploy jobs and upgrade upload-pages-artifact to v4"])
run(["git", "push", "origin", "main"])
print("ALL DONE")
