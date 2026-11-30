import json, subprocess, sys
from pathlib import Path

def run(cmd):
    print(f"=== {' '.join(cmd)} ===", flush=True)
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(r.returncode)

p = Path("frontend/data/bopomofo_dict.json")
data = json.loads(p.read_text(encoding="utf-8"))
chars_map = data["chars"]
rare_set = set(data["rare"])

# Avoid notorious polyphone characters as target homophones for TTS!
AVOID_HOMOPHONES = set(
    "著還長行樂為數給阿重得地的不了和差傳轉調好發相應供度乘華舍葉佛般若"
    "著說會要分少只行覺看都沒什麼看哪著覺朝省切藏降解乾單參落露角率空"
    "彈間教強便禁處量難背倒當分中正都更沒過還"
)

# Hand-picked ultra-clear unambiguous homophones for key Buddhist rare-char syllables
PREFERRED_HOMOPHONES = {
    "ㄊㄨㄢˊ": "團", "ㄑㄧˊ": "奇", "ㄅㄛ": "波", "ㄋㄡˋ": "糯", "ㄇㄧㄠˇ": "秒",
    "ㄕㄜˊ": "蛇", "ㄔㄨˋ": "觸", "ㄏㄡˊ": "猴", "ㄊㄚˋ": "踏", "ㄑㄧㄝˊ": "茄",
    "ㄆㄧˊ": "皮", "ㄔㄜ": "車", "ㄑㄩˊ": "渠", "ㄧㄥ": "英", "ㄌㄨㄛˋ": "洛",
    "ㄌㄧㄡˊ": "流", "ㄊㄢˊ": "談", "ㄐㄧㄢ": "間", "ㄒㄧ": "西", "ㄌㄥˊ": "稜",
    "ㄕㄨㄛˋ": "朔", "ㄉㄠ": "刀", "ㄏㄨㄢˊ": "環", "ㄔㄨㄤˊ": "床", "ㄈㄢˋ": "飯",
    "ㄔㄚˋ": "岔", "ㄏㄜ": "呵", "ㄐㄧㄚ": "加", "ㄉㄨㄛˇ": "朵", "ㄋㄧㄝˋ": "聶",
    "ㄆㄢˊ": "盤", "ㄙㄨㄛ": "縮", "ㄊㄨˊ": "圖", "ㄑㄧㄢ": "千", "ㄔㄣ": "稱",
    "ㄔ": "吃", "ㄍㄨㄟ": "規", "ㄔㄢˋ": "顫", "ㄧˋ": "意", "ㄑㄧˋ": "氣",
    "ㄈㄨ": "夫", "ㄊㄢˇ": "坦", "ㄧㄣˊ": "銀", "ㄋㄧㄝˋ": "聶", "ㄘㄨˋ": "促",
    "ㄓㄨˋ": "住", "ㄓㄢ": "沾", "ㄧㄣ": "音", "ㄑㄧㄣˊ": "勤", "ㄓㄥ": "爭",
    "ㄔㄢˇ": "產", "ㄎㄨㄤˊ": "狂", "ㄉㄨˋ": "杜", "ㄏㄨㄟˋ": "會", "ㄐㄧㄠ": "交",
    "ㄉㄧˋ": "弟", "ㄩㄣˋ": "運", "ㄌㄟˊ": "雷", "ㄐㄧㄣˇ": "緊", "ㄌㄧˋ": "力",
    "ㄘㄨ": "粗", "ㄍㄨㄤˇ": "廣", "ㄓㄥ": "爭", "ㄋㄧㄥˊ": "寧", "ㄔㄢˋ": "顫",
    "ㄧㄢˊ": "言", "ㄩˋ": "玉", "ㄑㄩ": "區", "ㄑㄧㄠˊ": "橋", "ㄜˋ": "餓",
    "ㄆㄧˊ": "皮", "ㄓㄢ": "沾", "ㄈㄚˊ": "罰", "ㄇㄟˋ": "妹", "ㄩㄢˊ": "元",
    "ㄐㄧㄝ": "接", "ㄒㄩ": "須", "ㄔˋ": "赤", "ㄐㄧˋ": "記", "ㄔㄠ": "超",
    "ㄗㄨㄢˇ": "攢", "ㄈㄢ": "翻", "ㄐㄧㄝˊ": "潔", "ㄐㄩ": "居", "ㄕ": "師",
    "ㄚ": "啊",
}

bopo_to_common = dict(PREFERRED_HOMOPHONES)

# For every other Bopomofo syllable, pick the lowest-Big5-code Level-1 common unambiguous char
candidates_by_bopo = {}
for ch, bp in chars_map.items():
    if bp in bopo_to_common:
        continue
    if ch in AVOID_HOMOPHONES or ch in rare_set:
        continue
    try:
        b = ch.encode("big5")
        code = (b[0] << 8) | b[1]
        if 0xA440 <= code <= 0xC67E:
            prev = candidates_by_bopo.get(bp)
            if prev is None or code < prev[0]:
                candidates_by_bopo[bp] = (code, ch)
    except UnicodeEncodeError:
        pass

for bp, (_, ch) in candidates_by_bopo.items():
    bopo_to_common[bp] = ch

data["bopo_to_common"] = bopo_to_common
p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"Updated {p}: bopo_to_common={len(bopo_to_common)} syllables ({p.stat().st_size/1024:.1f} KB)")

# Spot check rare Buddhist chars -> spoken homophone
for ch in ["摶", "筏", "祇", "鉢", "耨", "藐", "闍", "閦", "睺", "闥", "伽", "毗", "硨", "磲", "瓔", "珞", "覃", "昧", "懺", "偈"]:
    bp = chars_map.get(ch, "")
    hom = bopo_to_common.get(bp, "")
    print(f"  {ch} ({bp}) -> 朗讀為 '{hom}'")

run(["node", "--check", "frontend/app.js"])
run(["git", "add", "frontend/data/bopomofo_dict.json", "frontend/app.js", "frontend/index.html", "development-log.md", "test_safe_command.py"])
if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
    run(["git", "commit", "-m", "feat(tts): drive rare/Buddhist character TTS pronunciation from Bopomofo dictionary homophone map"])
run(["git", "push", "origin", "main"])
run([
    "npx.cmd", "-y", "firebase-tools@latest",
    "deploy", "--only", "hosting",
    "--project", "buddahsutra-reader",
])
print("ALL DONE")
