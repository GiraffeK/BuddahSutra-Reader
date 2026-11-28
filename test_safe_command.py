import json, re, subprocess, sys, urllib.request
from pathlib import Path

headers = {"User-Agent": "BuddhaSutraReader/2.0"}

def fetch_text(url):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8-sig")

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

print("Downloading CBETA official catalog.txt...", flush=True)
cat_txt = fetch_text("https://raw.githubusercontent.com/cbeta-git/CBReader2X/master/Bookcase/CBETA/catalog.txt")
lines = [ln.strip() for ln in cat_txt.splitlines() if ln.strip()]

print("Fetching cbeta-git/xml-p5a tree...", flush=True)
tree = json.loads(fetch_text("https://api.github.com/repos/cbeta-git/xml-p5a/git/trees/master?recursive=1"))
t_work_to_sutra_id = {}
for item in tree.get("tree", []):
    p = item.get("path", "")
    m = re.match(r"^T/(T\d+)/(T\d+n(\d+[A-Za-z]?))\.xml$", p)
    if m:
        vol, sutra_id, num = m.groups()
        t_work_to_sutra_id.setdefault(f"T{num}", sutra_id)

# Parse catalog.txt:
# T , 阿含部類 , , 01 , 0001 , 22 , 長阿含經 , 後秦 佛陀耶舍共竺佛念譯
t_works_meta = {}
for ln in lines:
    parts = [x.strip() for x in ln.split(",")]
    if len(parts) < 7 or parts[0] != "T":
        continue
    vol_num = parts[3]
    work_num = parts[4]
    if not re.match(r"^\d+[A-Za-z]?$", work_num):
        continue
    wk = f"T{work_num}"
    juan = int(parts[5]) if parts[5].isdigit() else 1
    raw_title = parts[6].strip()
    # Strip multi-volume range suffix like (第1卷-第200卷)
    clean_title = re.sub(r"\(第\d+卷-第\d+卷\)$", "", raw_title).strip()
    byline = ",".join(parts[7:]).strip() if len(parts) > 7 else ""
    if wk not in t_works_meta:
        t_works_meta[wk] = {
            "title": clean_title,
            "fascicle_count": juan,
            "translator": byline,
        }
    else:
        # Multi-volume work (e.g. T0220 spanning T05/T06/T07): accumulate juan count
        t_works_meta[wk]["fascicle_count"] += juan

print(f"Parsed {len(t_works_meta)} unique Taisho works from catalog.txt", flush=True)
assert len(t_works_meta) > 2000, f"Too few Taisho works: {len(t_works_meta)}"

TAISHO_RANGES = [
    (1, 151, "T_01_ahan"),
    (152, 219, "T_02_benyuan"),
    (220, 261, "T_03_bore"),
    (262, 277, "T_04_fahua"),
    (278, 309, "T_05_huayan"),
    (310, 373, "T_06_baoji"),
    (374, 396, "T_07_niepan"),
    (397, 424, "T_08_daji"),
    (425, 847, "T_09_jingji"),
    (848, 1420, "T_10_mijiao"),
    (1421, 1504, "T_11_lv"),
    (1505, 1535, "T_12_shijinglun"),
    (1536, 1563, "T_13_pitan"),
    (1564, 1578, "T_14_zhongguan"),
    (1579, 1627, "T_15_yujia"),
    (1628, 1692, "T_16_lunji"),
    (1693, 1803, "T_17_jingshu"),
    (1804, 1815, "T_18_lvshu"),
    (1816, 1850, "T_19_lunshu"),
    (1851, 2025, "T_20_zhuzong"),
    (2026, 2120, "T_21_shizhuan"),
    (2121, 2136, "T_22_shihui"),
    (2137, 2144, "T_23_waijiao"),
    (2145, 2184, "T_24_mulu"),
    (2732, 2920, "T_25_guyi"),
]

def resolve_division(work_code):
    m = re.match(r"^T(\d+)", work_code)
    if not m:
        return None
    n = int(m.group(1))
    for lo, hi, div_id in TAISHO_RANGES:
        if lo <= n <= hi:
            return div_id
    return None

for path_str in ["frontend/data/catalog.json", "translation_kb/catalog/taisho_tree.json"]:
    p = Path(path_str)
    if not p.exists():
        continue
    cat = json.loads(p.read_text(encoding="utf-8"))
    existing = {}
    for div in cat.get("divisions", []):
        for s in div.get("sutras", []):
            existing[s["sutra_id"]] = s

    buckets = {div["division_id"]: [] for div in cat.get("divisions", [])}
    for wk, sutra_id in sorted(t_work_to_sutra_id.items()):
        div_id = resolve_division(wk)
        if not div_id or div_id not in buckets:
            continue
        if sutra_id in existing:
            buckets[div_id].append(existing[sutra_id])
        else:
            meta = t_works_meta.get(wk)
            if not meta:
                continue
            buckets[div_id].append({
                "sutra_id": sutra_id,
                "title": meta["title"],
                "translator": meta["translator"],
                "fascicle_count": meta["fascicle_count"],
                "status": "planned",
                "available_fascicles": [],
                "local_fascicles": [],
            })

    for div in cat.get("divisions", []):
        did = div["division_id"]
        present = {s["sutra_id"] for s in buckets[did]}
        for s in div.get("sutras", []):
            if s["sutra_id"] not in present:
                buckets[did].append(s)
        buckets[did].sort(key=lambda s: s["sutra_id"])
        div["sutras"] = buckets[did]

    is_fe = "frontend" in path_str
    p.write_text(
        json.dumps(cat, ensure_ascii=False, separators=(",", ":") if is_fe else None, indent=None if is_fe else 2),
        encoding="utf-8",
    )
    total_sutras = sum(len(d["sutras"]) for d in cat["divisions"])
    print(f"Updated {path_str}: {total_sutras} sutras ({p.stat().st_size/1024:.1f} KB)")

cat = json.loads(Path("frontend/data/catalog.json").read_text(encoding="utf-8"))
for d in cat["divisions"]:
    print(f"  {d['name']} ({d['volumes']}): {len(d['sutras'])} 部")

# Validate JS syntax, commit, push, and deploy
run(["node", "--check", "frontend/app.js"])
run([
    "git", "add",
    "frontend/data/catalog.json",
    "translation_kb/catalog/taisho_tree.json",
    "frontend/app.js",
    "frontend/index.html",
    "development-log.md",
    "test_safe_command.py",
])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "feat(catalog): populate complete Taisho Tripitaka catalog (2400+ sutras across 25 divisions) with lazy sidebar rendering"])
run(["git", "push", "origin", "main"])
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
