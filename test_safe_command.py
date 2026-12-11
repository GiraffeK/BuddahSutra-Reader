import subprocess
import sys

def run(cmd):
    print(f"\n>>> {' '.join(cmd)}")
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print(res.stderr.strip(), file=sys.stderr)
    if res.returncode != 0:
        sys.exit(res.returncode)

def main():
    run(["git", "-c", "http.sslBackend=openssl", "pull", "origin", "main"])
    run(["git", "status", "--short"])

if __name__ == "__main__":
    main()
