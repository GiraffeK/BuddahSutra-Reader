import json, subprocess, sys
from pathlib import Path

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

# 1. Rebuild `rare` set cleanly inside existing frontend/data/bopomofo_dict.json
p = Path("frontend/data/bopomofo_dict.json")
data = json.loads(p.read_text(encoding="utf-8"))
chars_map = data["chars"]

# Strictly genuinely rare / hard-to-read Buddhist & classical single characters ONLY
STRICT_BUDDHIST_RARE = set(
    "耨藐鉢缽闍閦睺闥伽祇毗毘硨磲瓔珞瑠曇犍醯楞爍忉洹幢梵剎刹訶迦埵涅槃娑"
    "荼慳瞋癡皈懺詣訖敷袒婬躡蹙佇瞻慇懃諍諂誑嫉妬恚憍懈怠諦蘊翳羸饉癘麤獷"
    "猙獰羼閻鬱瞿僑頞鞞旃筏覃昧爰嗟吁敕勅偈鈔纂幡琥珀瑪瑙琉璃琉"
    "羯拘尸婆羅薩彌勒兜率焰竭"
)
# Remove any everyday character that most Taiwan adults easily read without Bopomofo
EVERYDAY_EXCLUDE = set("婆羅薩彌勒兜率焰竭琉璃瑪瑙琥珀懈怠嫉妒瞻仰")
STRICT_BUDDHIST_RARE -= EVERYDAY_EXCLUDE

rare_chars = set(STRICT_BUDDHIST_RARE)
for ch in chars_map:
    try:
        b = ch.encode("big5")
        code = (b[0] << 8) | b[1]
        # Big5 Level 1 common Traditional chars: 0xA440..0xC67E (5,401 chars)
        # Anything outside Level 1 (Level 2 rare chars & non-Big5 chars) is genuinely rare!
        if not (0xA440 <= code <= 0xC67E):
            rare_chars.add(ch)
    except UnicodeEncodeError:
        rare_chars.add(ch)

# Sanity assertions: common chars MUST NOT be in rare_chars!
for common_ch in ["三", "生", "無", "十", "真", "地", "利", "鬼", "羅", "提", "登", "若", "心", "佛", "法"]:
    assert common_ch not in rare_chars, f"Common char '{common_ch}' leaked into rare_chars!"
for hard_ch in ["耨", "藐", "鉢", "闍", "閦", "睺", "闥", "伽", "祇", "硨", "磲", "瓔", "珞", "筏", "覃", "昧"]:
    assert hard_ch in rare_chars, f"Hard char '{hard_ch}' missing from rare_chars!"

data["rare"] = "".join(sorted(rare_chars))
data["rare_count"] = len(rare_chars)
p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"Updated {p}: chars={data['char_count']}, phrases={data['phrase_count']}, rare={data['rare_count']} ({p.stat().st_size/1024:.1f} KB)")

# 2. Validate JS, commit, push feat/bopomofo-ruby, and re-deploy preview channel
run(["node", "--check", "frontend/app.js"])
run(["git", "add", "frontend/data/bopomofo_dict.json", "frontend/styles.css", "frontend/index.html", "frontend/app.js", "development-log.md", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "fix(bopomofo): fix rare-char filtering (no everyday chars) and add horizontal spacing between ruby annotations"])
run(["git", "push", "origin", "feat/bopomofo-ruby"])
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "hosting:channel:deploy", "bopomofo-preview",
    "--expires", "14d",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
