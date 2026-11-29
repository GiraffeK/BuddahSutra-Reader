import subprocess, sys

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

run(["git", "add", "cloudflare-worker/nvidia-proxy.js", "development-log.md", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "fix(worker): allow https://giraffek.github.io in NVIDIA NIM Cloudflare Worker CORS whitelist"])
run(["git", "push", "origin", "main"])
print("ALL DONE")
