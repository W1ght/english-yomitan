"""Second pass: contractions, tail noise, level-dict inflections.

Usage: python fix2.py <English dir> <out dir>
Reads the current (already fixed) dicts in <English dir>, writes replacements to <out dir>.
"""
import bisect
import glob
import json
import math
import os
import re
import statistics
import sys
import zipfile

from lemminflect import getAllInflections
from wordfreq import word_frequency

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)


def load(path: str, prefix: str) -> tuple[dict, list]:
    zf = zipfile.ZipFile(path)
    idx = json.loads(zf.read("index.json").decode("utf-8-sig"))
    rows: list = []
    for n in sorted(zf.namelist()):
        if n.startswith(prefix):
            rows += json.loads(zf.read(n).decode("utf-8-sig"))
    return idx, rows


def save(name: str, idx: dict, rows: list) -> None:
    with zipfile.ZipFile(os.path.join(OUT, name), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.json", json.dumps(idx, ensure_ascii=False, indent=1))
        for i in range(0, len(rows), 10000):
            zf.writestr(f"term_meta_bank_{i // 10000 + 1}.json", json.dumps(rows[i : i + 10000], ensure_ascii=False))
    print(f"wrote {name}: {len(rows)}")


def val(v) -> int:
    return v if isinstance(v, int) else v["value"]


def one(pattern: str) -> str:
    hits = glob.glob(os.path.join(SRC, pattern))
    assert len(hits) == 1, (pattern, hits)
    return hits[0]


CONTRACTIONS = """don't doesn't didn't isn't aren't wasn't weren't haven't hasn't hadn't can't couldn't
won't wouldn't shouldn't mustn't needn't shan't ain't
i'm you're we're they're i've you've we've they've i'll you'll he'll she'll we'll they'll it'll that'll
i'd you'd he'd she'd we'd they'd he's she's it's that's what's there's here's who's where's how's let's
y'all""".split()

# lemma-list (COCA) mapping: contraction -> lemma that carries its frequency
COCA_LEMMA = {
    "don't": "do", "doesn't": "do", "didn't": "do", "isn't": "be", "aren't": "be", "wasn't": "be",
    "weren't": "be", "ain't": "be", "haven't": "have", "hasn't": "have", "hadn't": "have", "can't": "can",
    "couldn't": "could", "won't": "will", "wouldn't": "would", "shouldn't": "should", "mustn't": "must",
    "needn't": "need", "shan't": "shall",
}


def pav_nonincreasing(ys: list[float]) -> list[float]:
    """Isotonic (non-increasing) least-squares fit, pool-adjacent-violators."""
    blocks: list[list[float]] = []  # [mean, weight, count]
    for y in ys:
        blocks.append([y, 1.0, 1])
        while len(blocks) > 1 and blocks[-2][0] < blocks[-1][0]:
            m2, w2, c2 = blocks.pop()
            m1, w1, c1 = blocks.pop()
            blocks.append([(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2, c1 + c2])
    out: list[float] = []
    for m, _, c in blocks:
        out += [m] * c
    return out


def estimate_contractions(rows: list) -> tuple[int, float]:
    """Fill missing contractions: map wordfreq frequency onto this list's rank scale.

    eq(rank) = running median of wordfreq log-frequency of the list's words around that rank;
    a corpus offset is learned from the contractions the list already has.
    """
    rank = {r[0]: val(r[2]) for r in rows}
    pairs = sorted((rk, math.log(f)) for w, rk in rank.items() if (f := word_frequency(w, "en")) > 0)
    ranks = [p[0] for p in pairs]
    logs = [p[1] for p in pairs]
    # rank-proportional window: fine near the top, smooth in the tail
    pos = sorted({int(round(1.03 ** k)) - 1 for k in range(0, 600)} | set(range(0, 200)))
    pos = [i for i in pos if i < len(logs)]
    eq = []
    for i in pos:
        half = max(1, int(i * 0.08))
        eq.append(statistics.median(logs[max(0, i - half) : i + half + 1]))
    eq_r = [ranks[i] for i in pos]
    eq = pav_nonincreasing(eq)  # monotone: rarer ranks never look more frequent

    def eq_at(rk: int) -> float:
        return eq[max(0, bisect.bisect_right(eq_r, rk) - 1)]

    offs = [eq_at(rank[c]) - math.log(word_frequency(c, "en")) for c in CONTRACTIONS if c in rank and c != "y'all" and word_frequency(c, "en") > 0]
    offset = statistics.median(offs) if offs else 0.0
    neg = [-x for x in eq]
    added = 0
    for c in CONTRACTIONS:
        f = word_frequency(c, "en")
        if c in rank or f <= 0:
            continue
        target = math.log(f) + offset
        i = bisect.bisect_left(neg, -target)
        if i == 0:
            rk = eq_r[0]
        elif i >= len(eq_r):
            rk = eq_r[-1]
        else:
            a, b = eq[i - 1], eq[i]
            t = (a - target) / (a - b) if a != b else 0.0
            rk = int(round(math.exp(math.log(eq_r[i - 1]) + t * (math.log(eq_r[i]) - math.log(eq_r[i - 1])))))
        rows.append([c, "freq", {"value": rk, "displayValue": f"≈{rk}（估）"}])
        added += 1
    return added, offset


def note(idx: dict, text: str) -> None:
    idx["description"] += "；" + text


# headwords of all definition dictionaries + all freq lists: attestation set for tail cleanup
attested: dict[str, int] = {}
freq_paths = []
for p in glob.glob(os.path.join(SRC, "*.zip")):
    names = zipfile.ZipFile(p).namelist()
    if any(n.startswith("term_meta_bank") for n in names):
        freq_paths.append(p)
    elif any(n.startswith("term_bank") for n in names):
        _, rows = load(p, "term_bank")
        for w in {r[0].lower() for r in rows}:
            attested[w] = attested.get(w, 0) + 100  # a dictionary headword counts as strong evidence
        print("headwords from", os.path.basename(p), len(rows), flush=True)
freq_sets = {}
for p in freq_paths:
    _, rows = load(p, "term_meta_bank")
    freq_sets[p] = {r[0] for r in rows}
    for w in freq_sets[p]:
        attested[w] = attested.get(w, 0) + 1

for p in sorted(freq_paths):
    base = os.path.basename(p)
    idx, rows = load(p, "term_meta_bank")
    title = idx["title"]
    if title in ("Ngram 短语", "OALD 分级"):
        continue
    changed = False
    if title == "Web":  # Ngram tail = genuine rare words (cachinnating...), Web tail = URL junk / foreign words
        # tail noise: in the rarer half, keep only words some other list or a dictionary also has
        maxr = max(val(r[2]) for r in rows)
        before = len(rows)
        rows = [r for r in rows if val(r[2]) <= maxr // 2 or attested.get(r[0], 0) - 1 >= 1]
        dropped = before - len(rows)
        note(idx, f"删除后半段 {dropped} 条只在本表出现、任何词典和其他 10 部词频表都没有的噪声词（排名保持原值）")
        changed = True
    if title == "COCA":
        have = {r[0] for r in rows}
        rk = {r[0]: val(r[2]) for r in rows}
        n = 0
        for c, lem in COCA_LEMMA.items():
            if c not in have and lem in rk:
                rows.append([c, "freq", {"value": rk[lem], "displayValue": f"{rk[lem]}（{lem}）"}])
                n += 1
        note(idx, f"补 {n} 条 n't 缩约形，排名取助动词原形")
        changed = True
    elif title not in ("wordfreq",):
        if title in ("SUBTLEXuk", "Ngram", "Web"):
            # these corpora split "don't" as "do" + "n't": "don" is the name Don, so the
            # first-pass stem ranks (don/doesn/...) were wrong. Drop them.
            stems = r"（(don|doesn|didn|isn|aren|wasn|weren|haven|hasn|hadn|couldn|wouldn|shouldn|mustn|needn|ain)）$"
            before = len(rows)
            rows = [r for r in rows if not (isinstance(r[2], dict) and re.search(stems, r[2]["displayValue"]))]
            print(title, "dropped wrong stem rows", before - len(rows))
            idx["description"] = re.sub(r"；Fushi 修订 2026-12-07：补 \d+ 条缩约形[^；]*", "；Fushi 修订 2026-12-07", idx["description"])
        if title == "SUBTLEXuk":
            rk = {r[0]: val(r[2]) for r in rows}
            for stem, full in [("ca", "can't"), ("wo", "won't"), ("sha", "shan't")]:
                if full not in rk and stem in rk:
                    rows.append([full, "freq", {"value": rk[stem], "displayValue": f"{rk[stem]}（{stem}）"}])
            note(idx, "本语料按 ca/wo/sha + n't 切词，can't / won't / shan't 取 ca / wo / sha 的排名，I'm 取 m 的排名")
        n, off = estimate_contractions(rows)
        if n:
            note(idx, f"语料拆了撇号、无法直接还原的 {n} 条缩约形按 wordfreq 频率折算到本表排名（本表与 wordfreq 的缩约形频率偏移 {off:+.2f} 已校正），显示为「≈排名（估）」")
            changed = True
        print(title, "contractions est", n, "offset", round(off, 2))
    if changed:
        name = re.sub(r"词条数\d+", f"词条数{len(rows)}", base)
        save(name, idx, rows)
        if name != base:
            print("RENAMED", base, "->", name)

# level dict: add inflected forms carrying the lemma's level
p = one("21_Level_*.zip")
idx, rows = load(p, "term_meta_bank")
have = {r[0] for r in rows}
added = {}
for term, _, v in sorted(rows, key=lambda r: val(r[2])):
    if " " in term:
        continue
    for forms in getAllInflections(term).values():
        for f in forms:
            if f not in have and f not in added:
                added[f] = [f, "freq", {"value": v["value"], "displayValue": f"{v['displayValue']}（{term}）"}]
for f, lem in {"am": "be", "is": "be", "are": "be", "was": "be", "were": "be", "been": "be", "being": "be"}.items():
    src = next((r for r in rows if r[0] == lem), None)
    if src and f not in have:
        added[f] = [f, "freq", {"value": src[2]["value"], "displayValue": f"{src[2]['displayValue']}（{lem}）"}]
rows += list(added.values())
note(idx, f"按 lemminflect 补 {len(added)} 个屈折变形（went、children 等），级别取原形，显示为「级别（原形）」")
save(re.sub(r"词条数\d+", f"词条数{len(rows)}", os.path.basename(p)), idx, rows)
