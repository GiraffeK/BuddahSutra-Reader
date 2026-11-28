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

cat_txt = fetch_text("https://raw.githubusercontent.com/cbeta-git/CBReader2X/master/Bookcase/CBETA/catalog.txt")
lines = [ln.strip() for ln in cat_txt.splitlines() if ln.strip()]

tree = json.loads(fetch_text("https://api.github.com/repos/cbeta-git/xml-p5a/git/trees/master?recursive=1"))
t_work_to_sutra_id = {}
for item in tree.get("tree", []):
    p = item.get("path", "")
    m = re.match(r"^T/(T\d+)/(T\d+n(\d+[A-Za-z]?))\.xml$", p)
    if m:
        vol, sutra_id, num = m.groups()
        t_work_to_sutra_id.setdefault(f"T{num}", sutra_id)

t_works_meta = {}
for ln in lines:
    parts = [x.strip() for x in ln.split(",")]
    if len(parts) < 7 or parts[0] != "T":
        continue
    work_num = parts[4]
    if not re.match(r"^\d+[A-Za-z]?$", work_num):
        continue
    wk = f"T{work_num}"
    juan = int(parts[5]) if parts[5].isdigit() else 1
    clean_title = re.sub(r"\(第\d+卷-第\d+卷\)$", "", parts[6].strip()).strip()
    byline = ",".join(parts[7:]).strip() if len(parts) > 7 else ""
    if wk not in t_works_meta:
        t_works_meta[wk] = {"title": clean_title, "fascicle_count": juan, "translator": byline}
    else:
        t_works_meta[wk]["fascicle_count"] += juan

# Map by official division index (0..24) so division_id spelling can never mismatch!
TAISHO_RANGES_BY_IDX = [
    (1, 151, 0),     # 阿含部
    (152, 219, 1),   # 本緣部
    (220, 261, 2),   # 般若部
    (262, 277, 3),   # 法華部
    (278, 309, 4),   # 華嚴部
    (310, 373, 5),   # 寶積部
    (374, 396, 6),   # 涅槃部
    (397, 424, 7),   # 大集部
    (425, 847, 8),   # 經集部
    (848, 1420, 9),  # 密教部
    (1421, 1504, 10),# 律部
    (1505, 1535, 11),# 釋經論部
    (1536, 1563, 12),# 毘曇部
    (1564, 1578, 13),# 中觀部
    (1579, 1627, 14),# 瑜伽部
    (1628, 1692, 15),# 論集部
    (1693, 1803, 16),# 經疏部
    (1804, 1815, 17),# 律疏部
    (1816, 1850, 18),# 論疏部
    (1851, 2025, 19),# 諸宗部
    (2026, 2120, 20),# 史傳部
    (2121, 2136, 21),# 事彙部
    (2137, 2144, 22),# 外教部
    (2145, 2184, 23),# 目錄部
    (2732, 2920, 24),# 古逸部・疑似部
]

def resolve_div_idx(work_code):
    m = re.match(r"^T(\d+)", work_code)
    if not m:
        return None
    n = int(m.group(1))
    for lo, hi, idx in TAISHO_RANGES_BY_IDX:
        if lo <= n <= hi:
            return idx
    return None

for path_str in ["frontend/data/catalog.json", "translation_kb/catalog/taisho_tree.json"]:
    p = Path(path_str)
    if not p.exists():
        continue
    cat = json.loads(p.read_text(encoding="utf-8"))
    divs = cat.get("divisions", [])
    assert len(divs) == 25, f"expected 25 divisions, got {len(divs)}"
    existing = {s["sutra_id"]: s for div in divs for s in div.get("sutras", [])}
    buckets = [[] for _ in range(25)]

    for wk, sutra_id in sorted(t_work_to_sutra_id.items()):
        idx = resolve_div_idx(wk)
        if idx is None:
            continue
        if sutra_id in existing:
            buckets[idx].append(existing[sutra_id])
        else:
            meta = t_works_meta.get(wk)
            if not meta:
                continue
            buckets[idx].append({
                "sutra_id": sutra_id,
                "title": meta["title"],
                "translator": meta["translator"],
                "fascicle_count": meta["fascicle_count"],
                "status": "planned",
                "available_fascicles": [],
                "local_fascicles": [],
            })

    for i, div in enumerate(divs):
        present = {s["sutra_id"] for s in buckets[i]}
        for s in div.get("sutras", []):
            if s["sutra_id"] not in present:
                buckets[i].append(s)
        buckets[i].sort(key=lambda s: s["sutra_id"])
        div["sutras"] = buckets[i]

    is_fe = "frontend" in path_str
    p.write_text(
        json.dumps(cat, ensure_ascii=False, separators=(",", ":") if is_fe else None, indent=None if is_fe else 2),
        encoding="utf-8",
    )
    total_sutras = sum(len(d["sutras"]) for d in divs)
    print(f"Updated {path_str}: {total_sutras} sutras ({p.stat().st_size/1024:.1f} KB)")

cat = json.loads(Path("frontend/data/catalog.json").read_text(encoding="utf-8"))
for d in cat["divisions"]:
    print(f"  {d['name']} ({d['volumes']}): {len(d['sutras'])} 部")
    assert len(d["sutras"]) > 0, f"Empty division: {d['name']}"

run(["git", "add", "frontend/data/catalog.json", "translation_kb/catalog/taisho_tree.json", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "fix(catalog): fill remaining 3 divisions (律部, 史傳部, 古逸部・疑似部) to reach all 2,457 Taisho works"])
run(["git", "push", "origin", "main"])
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
