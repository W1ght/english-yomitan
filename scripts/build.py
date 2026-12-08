"""Fix existing English Yomitan frequency dicts and build new ones.

Usage: python build.py <English dir> <download dir> <out dir>
"""
import collections
import glob
import gzip
import json
import os
import re
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8")
SRC, DL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
REV = "2026-12-07"
HAS_LETTER = re.compile(r"[a-z]", re.I)


def read_bank(path: str, prefix: str) -> tuple[dict, list]:
    zf = zipfile.ZipFile(path)
    idx = json.loads(zf.read("index.json").decode("utf-8-sig"))
    rows: list = []
    for n in sorted(zf.namelist()):
        if n.startswith(prefix):
            rows += json.loads(zf.read(n).decode("utf-8-sig"))
    return idx, rows


def write_dict(name: str, index: dict, rows: list) -> None:
    path = os.path.join(OUT, name)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.json", json.dumps(index, ensure_ascii=False, indent=1))
        for i in range(0, len(rows), 10000):
            zf.writestr(
                f"term_meta_bank_{i // 10000 + 1}.json",
                json.dumps(rows[i : i + 10000], ensure_ascii=False),
            )
    print(f"wrote {name}: {len(rows)} rows")


def find(pattern: str) -> str:
    hits = glob.glob(os.path.join(SRC, pattern))
    assert len(hits) == 1, (pattern, hits)
    return hits[0]


# --- n't contractions: tokenizers split "doesn't" into "doesn" + "t", so the
# stem's rank is the contraction's rank. Only stems that are not real words.
NT_STEMS = {
    "don": "don't", "doesn": "doesn't", "didn": "didn't", "isn": "isn't",
    "aren": "aren't", "wasn": "wasn't", "weren": "weren't", "haven": "haven't",
    "hasn": "hasn't", "hadn": "hadn't", "couldn": "couldn't",
    "wouldn": "wouldn't", "shouldn": "shouldn't", "mustn": "mustn't",
    "needn": "needn't", "ain": "ain't",
}


def add_contractions(rows: list, with_im: bool) -> int:
    have = {r[0] for r in rows}
    rank = {r[0]: r[2] for r in rows}
    stems = dict(NT_STEMS)
    if with_im:  # subtitle corpora: a bare "m" token is almost only I'm
        stems["m"] = "i'm"
    added = 0
    for stem, full in stems.items():
        if stem in rank and full not in have:
            rows.append([full, "freq", {"value": rank[stem], "displayValue": f"{rank[stem]}（{stem}）"}])
            added += 1
    return added


FIX_NOTE = "；Fushi 修订 2026-12-07："

# 1. Brown: drop Excel-mangled dates and truncated hyphen fragments.
p = find("14_Freq_*.zip")
idx, rows = read_bank(p, "term_meta_bank")
before = len(rows)
rows = [r for r in rows if not re.search(r"\d{4}-\d\d-\d\d", r[0]) and not r[0].startswith("-") and not r[0].endswith("-")]
dropped = before - len(rows)
n = add_contractions(rows, with_im=False)
idx["revision"] = REV
idx["description"] += f"{FIX_NOTE}删除 {dropped} 条脏条目（被 Excel 转成日期的词、截断的连字符残片），补 {n} 条 n't 缩约形（取词干排名）"
write_dict(os.path.basename(p).replace("词条数47223", f"词条数{len(rows)}"), idx, rows)

# 2. Subtitle / books / web lists: add contractions.
for pat, with_im in [("13_Freq_*.zip", True), ("SUBTLEXus*.zip", True), ("15_Freq_*.zip", False), ("16_Freq_*.zip", False)]:
    p = find(pat)
    idx, rows = read_bank(p, "term_meta_bank")
    old_n = len(rows)
    n = add_contractions(rows, with_im)
    idx["revision"] = REV
    extra = "、I'm（取 m 排名）" if with_im else ""
    idx["description"] += f"{FIX_NOTE}补 {n} 条缩约形（n't 系取词干排名{extra}）；原语料把撇号拆开，can't / won't 无法还原"
    name = os.path.basename(p).replace(f"词条数{old_n}", f"词条数{len(rows)}")
    write_dict(name, idx, rows)

# 3. COCA: lemma-only list -> add inflected forms with the lemma's rank.
from lemminflect import getAllInflections  # noqa: E402

p = find("COCA60k*.zip")
idx, rows = read_bank(p, "term_meta_bank")
have = {r[0] for r in rows}
added: dict[str, list] = {}
for term, _, rank in sorted(rows, key=lambda r: r[2]):
    if " " in term or not term.isascii():
        continue
    for forms in getAllInflections(term).values():
        for f in forms:
            f = f.lower()
            if f != term and f not in have and f not in added:
                added[f] = [f, "freq", {"value": rank, "displayValue": f"{rank}（{term}）"}]
irregular_be = {"am": "be", "is": "be", "are": "be", "was": "be", "were": "be", "been": "be", "being": "be"}
for f, lem in irregular_be.items():
    if f not in have and lem in have:
        r = next(x[2] for x in rows if x[0] == lem)
        added[f] = [f, "freq", {"value": r, "displayValue": f"{r}（{lem}）"}]
rows += list(added.values())
idx.update(
    revision=REV,
    description="COCA 60k 词元（lemma）频率表" + f"{FIX_NOTE}按 lemminflect 补 {len(added)} 个屈折变形，排名取所属原形，显示为「排名（原形）」",
    frequencyMode="rank-based",
    targetLanguage="en",
)
write_dict(f"COCA60k_freq_yomitan_词条数{len(rows)}_补变形.zip", idx, rows)


def rank_rows(counts: list[tuple[str, int]]) -> list:
    counts.sort(key=lambda x: -x[1])
    return [[w, "freq", i + 1] for i, (w, _) in enumerate(counts)]


def new_index(title: str, desc: str, attribution: str, url: str) -> dict:
    return {
        "title": title, "revision": REV, "format": 3, "author": "Fushi 自制",
        "description": desc, "attribution": attribution, "url": url,
        "sourceLanguage": "en", "targetLanguage": "en", "frequencyMode": "rank-based",
    }


# 4. OpenSubtitles 2018 (hermitdave), keep tokens seen >= 5 times.
c: list[tuple[str, int]] = []
with open(os.path.join(DL, "en_full.txt"), encoding="utf-8") as fh:
    for line in fh:
        w, _, cnt = line.rstrip("\n").rpartition(" ")
        cnt = int(cnt)
        if cnt >= 5 and HAS_LETTER.search(w):
            c.append((w.lower(), cnt))
merged = collections.Counter()
for w, cnt in c:
    merged[w] += cnt
rows = rank_rows(list(merged.items()))
n_os = add_contractions(rows, with_im=False)
write_dict(
    f"17_Freq_影视，词条数{len(rows)}，OpenSubtitles2018，自制.zip",
    new_index("OpenSubtitles2018", "OpenSubtitles 2018 英语字幕词频（约 7.5 亿词），保留出现 ≥5 次的词，语料把撇号拆开，n't 系缩约形取词干排名（共 " + str(n_os) + " 条），I'm / can't / won't 无法还原", "hermitdave/FrequencyWords（OpenSubtitles 2018, opus.nlpl.eu），CC BY-SA 4.0", "https://github.com/hermitdave/FrequencyWords"),
    rows,
)

# 5. BNC (Kilgarriff all.num): sum over POS; multiword units use "_".
merged = collections.Counter()
with gzip.open(os.path.join(DL, "all.num.gz"), "rt", encoding="latin-1") as fh:
    for line in fh:
        parts = line.split()
        if len(parts) != 4 or parts[1].startswith("!!"):
            continue
        cnt, w = int(parts[0]), parts[1].lower().replace("_", " ")
        if cnt >= 3 and HAS_LETTER.search(w) and "&" not in w and not w.endswith("n't"):
            merged[w] += cnt
rows = rank_rows(list(merged.items()))
# BNC splits "can't" -> "ca" + "n't", "won't" -> "wo" + "n't", "I'm" -> "I" + "'m".
brank = {r[0]: r[2] for r in rows}
for stem, full in [("ca", "can't"), ("wo", "won't"), ("'m", "i'm")]:
    if stem in brank:
        rows.append([full, "freq", {"value": brank[stem], "displayValue": f"{brank[stem]}（{stem}）"}])
write_dict(
    f"18_Freq_综合，词条数{len(rows)}，英国_BNC，自制.zip",
    new_index("BNC", "British National Corpus 词频（1 亿词，90% 书面 + 10% 口语，英式），各词性合计，保留出现 ≥3 次的词，含 BNC 标注的多词单位（如 in spite of）；BNC 把 do/does/did 与 n't 拆开，don't 类无法还原，can't / won't / I'm 取 ca / wo / 'm 的排名", "Adam Kilgarriff, BNC word frequency lists (all.num)", "https://www.kilgarriff.co.uk/bnc-readme.html"),
    rows,
)

# 6. wordfreq (multi-source, to ~2021).
from wordfreq import iter_wordlist, word_frequency  # noqa: E402

rows = []
for w in iter_wordlist("en", "large"):
    if HAS_LETTER.search(w):
        rows.append([w, "freq", len(rows) + 1])
write_dict(
    f"19_Freq_网络，词条数{len(rows)}，wordfreq多源，自制.zip",
    new_index("wordfreq", "wordfreq 3.1 英语综合词频（Wikipedia、Reddit、Twitter、新闻、OpenSubtitles、Google Books 等，数据截至约 2021 年）", "Robyn Speer, wordfreq 3.1.1, CC BY-SA 4.0", "https://github.com/rspeer/wordfreq"),
    rows,
)

# 7. OALD levels as a frequency-style tag (lower = easier).
LEVELS = ["A1", "A2", "B1", "B2", "C1"]
_, orows = read_bank(find("OALD10_Yomitan_V3.3.0.zip"), "term_bank")
best: dict[str, tuple] = {}
for r in orows:
    tags = (r[2] or "").split()
    if "non-lemma" in tags:
        continue
    lv = next((l for l in LEVELS if l in tags), None)
    lst = "3000" if "Oxford3000" in tags else "5000" if "Oxford5000" in tags else None
    opal = "OPAL" in tags
    if not (lv or lst or opal):
        continue
    key = (LEVELS.index(lv) + 1) if lv else 6
    cur = best.get(r[0])
    if cur is None or key < cur[0]:
        best[r[0]] = (key, lv, lst, opal or (cur[3] if cur else False))
    elif opal:
        best[r[0]] = (*cur[:3], True)
rows = []
for term, (key, lv, lst, opal) in sorted(best.items(), key=lambda kv: (kv[1][0], kv[0])):
    label = "·".join(x for x in [lv, f"Oxford {lst}" if lst else None, "OPAL" if opal else None] if x)
    rows.append([term, "freq", {"value": key, "displayValue": label}])
write_dict(
    f"21_Level_分级，词条数{len(rows)}，OALD10_CEFR_Oxford3000_5000_OPAL，自制.zip",
    new_index("OALD 分级", "牛津高阶第 10 版的 CEFR 级别（A1～C1）、Oxford 3000/5000 与学术词表 OPAL 标记，以词频形式显示（数值 1～5 对应 A1～C1，6 = 仅 OPAL）；多词性取最低级别", "Oxford Advanced Learner's Dictionary 10th ed.（标签取自本目录 OALD10 Yomitan 版）", "https://www.oxfordlearnersdictionaries.com/about/wordlists"),
    rows,
)
