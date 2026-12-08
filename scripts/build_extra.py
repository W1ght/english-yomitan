"""Build ECDICT (term + exam level), NGSL level and English IPA dictionaries.

Usage: python build_extra.py <dl_dir> <out_dir>
"""
import collections
import csv
import json
import os
import re
import sys
import zipfile

from lemminflect import getAllInflections, getAllLemmas

sys.stdout.reconfigure(encoding="utf-8")
csv.field_size_limit(10**8)
DL, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
REV = "2026-12-08"
BANK_LIMIT = 12_000_000
UPOS_RULE = {"VERB": "v", "NOUN": "n", "ADJ": "adj", "ADV": "adv"}


def write_zip(path: str, index: dict, banks: dict[str, list], tags: list | None = None) -> None:
    zo = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED)
    zo.writestr("index.json", json.dumps(index, ensure_ascii=False, indent=1))
    if tags:
        zo.writestr("tag_bank_1.json", json.dumps(tags, ensure_ascii=False))
    for prefix, rows in banks.items():
        bank, size, no = [], 0, 1
        for r in rows:
            b = len(json.dumps(r, ensure_ascii=False).encode("utf-8")) + 1
            if bank and size + b > BANK_LIMIT:
                zo.writestr(f"{prefix}_{no}.json", json.dumps(bank, ensure_ascii=False, separators=(",", ":")))
                bank, size, no = [], 0, no + 1
            bank.append(r)
            size += b
        if bank:
            zo.writestr(f"{prefix}_{no}.json", json.dumps(bank, ensure_ascii=False, separators=(",", ":")))
    zo.close()
    print("wrote", path, {k: len(v) for k, v in banks.items()}, f"{os.path.getsize(path) / 1e6:.1f} MB")


def twin_rows(rows: list) -> list:
    """Curly-apostrophe twins for Yomitan (Fushi normalizes ’/' itself)."""
    keys = {r[0] for r in rows}
    extra = []
    for r in rows:
        if "'" in r[0]:
            t = r[0].replace("'", "’")
            if t not in keys:
                keys.add(t)
                extra.append([t] + r[1:])
    return rows + extra


def lem_rules(word: str) -> set[str]:
    w = word.lower()
    out = {UPOS_RULE[u] for u in getAllLemmas(w) if u in UPOS_RULE}
    for upos, rule in UPOS_RULE.items():
        if getAllInflections(w, upos=upos):
            out.add(rule)
    return out


POS_PREFIX = {"n": "n", "v": "v", "vt": "v", "vi": "v", "a": "adj", "adj": "adj", "ad": "adv", "adv": "adv"}


def rules_for(term: str, trans_lines: list[str]) -> str:
    if not re.search("[A-Za-z]", term) or term.startswith("-") or term.endswith("-"):
        return ""
    toks = term.split()
    hint = set()
    for line in trans_lines:
        m = re.match(r"^([a-z]+)\.\s", line)
        if m and m.group(1) in POS_PREFIX:
            hint.add(POS_PREFIX[m.group(1)])
    if len(toks) == 1:
        r = hint | lem_rules(term)
        return " ".join(sorted(r))  # unknown to POS + lexicon: exact match only (ECDICT has much noise)
    r = set()
    first, last = toks[0], toks[-1]
    if "v" in hint or (first[:1].islower() and "v" in lem_rules(first)):
        r.add("v_phr")
    if "n" in hint or (last.isalpha() and "n" in lem_rules(last)):
        r.add("n")
    return " ".join(sorted(r))


# ---------------------------------------------------------------- ECDICT
EXAM = [("zk", "中考"), ("gk", "高考"), ("cet4", "四级"), ("cet6", "六级"), ("ky", "考研"),
        ("ielts", "雅思"), ("toefl", "托福"), ("gre", "GRE")]
EXAM_NAME = dict(EXAM)
EXAM_RANK = {k: i + 1 for i, (k, _) in enumerate(EXAM)}
POS_LABEL = re.compile(r"^((?:[a-z]+\.\s*)+|\[[^\]]+\]\s*)")

term_rows, exam_rows = [], []
used_tags = set()
with open(os.path.join(DL, "ecdict", "ecdict.csv"), encoding="utf-8") as fh:
    for row in csv.DictReader(fh):
        word = row["word"].strip()
        trans = row["translation"].strip()
        if not word or not trans or not re.search(r"[A-Za-z]", word):
            continue
        lines = [ln.strip() for ln in trans.split("\\n") if ln.strip()]
        content = []
        ph = row["phonetic"].strip()
        if ph:
            content.append({"tag": "div", "data": {"ecdict": "phonetic"}, "content": f"/{ph}/"})
        items = []
        for ln in lines:
            m = POS_LABEL.match(ln)
            if m:
                items.append({"tag": "li", "content": [
                    {"tag": "span", "data": {"ecdict": "pos"}, "style": {"fontStyle": "italic", "color": "#888"},
                     "content": m.group(1).strip() + " "}, ln[m.end():]]})
            else:
                items.append({"tag": "li", "content": ln})
        content.append({"tag": "ul", "style": {"listStyleType": "none", "paddingLeft": "0"}, "content": items})
        exch = dict(p.split(":", 1) for p in row["exchange"].split("/") if ":" in p)
        forms = [exch[k] for k in ("p", "d", "i", "3", "s", "r", "t") if exch.get(k) and exch[k] != word]
        if forms:
            content.append({"tag": "div", "style": {"fontSize": "0.85em", "color": "#888"},
                            "content": "变形：" + " / ".join(dict.fromkeys(forms))})
        tags = []
        if row["collins"].strip() and row["collins"] != "0":
            tags.append("★" * int(row["collins"]))
        if row["oxford"].strip() == "1":
            tags.append("牛津3000")
        exam_keys = [k for k, _ in EXAM if k in row["tag"].split()]
        tags += [EXAM_NAME[k] for k in exam_keys]
        used_tags.update(tags)
        # ECDICT pads its 780k words with names, places and acronyms (giv, tak, tako, wer, childre ...).
        # Without an English definition, a lexicon lemma or any learner marker, such a word may only be
        # matched as typed: reaching it through deinflection (taken → tak) is noise.
        known = bool(row["definition"].strip()) or bool(tags) or (len(word.split()) == 1 and lem_rules(word))
        rules = rules_for(word, lines) if known or " " in word else ""
        term_rows.append([word, "", " ".join(tags), rules, 0,
                          [{"type": "structured-content", "content": content}], 0, ""])
        if exam_keys:
            exam_rows.append([word, "freq", {"value": min(EXAM_RANK[k] for k in exam_keys),
                                             "displayValue": "·".join(EXAM_NAME[k] for k in exam_keys)}])

tag_bank = []
for t in sorted(used_tags):
    if t.startswith("★"):
        tag_bank.append([t, "frequent", -len(t), f"柯林斯星级 {len(t)} 星（越多越常用）", 0])
    elif t == "牛津3000":
        tag_bank.append([t, "frequent", 0, "牛津 3000 核心词", 0])
    else:
        tag_bank.append([t, "exam", 0, f"{t}词汇", 0])
ATTR = "ECDICT by skywind3000 (MIT License) https://github.com/skywind3000/ECDICT"
write_zip(os.path.join(OUT, f"ECDICT_简明英汉，词条数{len(twin_rows(term_rows))}，skywind3000_ECDICT_MIT.zip"), {
    "title": "ECDICT 简明英汉", "revision": REV, "format": 3, "sequenced": False,
    "author": "skywind3000（Fushi 转换）", "url": "https://github.com/skywind3000/ECDICT",
    "attribution": ATTR, "sourceLanguage": "en", "targetLanguage": "zh",
    "description": "ECDICT 开源英汉词典（约 77 万条，含大量专业词、短语、专有名词）的 Yomitan 版：音标、分词性中文释义、词形变化；"
                   "柯林斯星级、牛津 3000、中考～GRE 考试范围做成标签；按词性补齐 rules 让屈折形能还原命中；补弯撇号写法。"},
    {"term_bank": twin_rows(term_rows)}, tag_bank)
write_zip(os.path.join(OUT, f"22_Level_考试，词条数{len(twin_rows(exam_rows))}，ECDICT_中考高考四六级考研雅思托福GRE，自制.zip"), {
    "title": "考试分级", "revision": REV, "format": 3, "frequencyMode": "rank-based",
    "author": "skywind3000（Fushi 转换）", "url": "https://github.com/skywind3000/ECDICT", "attribution": ATTR,
    "sourceLanguage": "en", "targetLanguage": "en",
    "description": "该词出现在哪些考试词表里（ECDICT 标注）：中考、高考、四级、六级、考研、雅思、托福、GRE。"
                   "数值是最早出现的考试级别（1=中考 … 8=GRE），越小越基础；显示全部考试名。"},
    {"term_meta_bank": twin_rows(exam_rows)})

# ---------------------------------------------------------------- NGSL family
NG = os.path.join(DL, "ngsl", "csv")


def read_lemmas(fn: str) -> list[list[str]]:
    raw = open(os.path.join(NG, fn), "rb").read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    out = []
    for ln in text.splitlines():
        if ln.startswith("##"):
            continue
        forms = [f.strip() for f in ln.split(",") if f.strip()]
        if forms:
            out.append(forms)
    return out


def read_rank(fn: str) -> dict[str, int]:
    raw = open(os.path.join(NG, fn), "rb").read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    rd = csv.reader(text.splitlines())
    next(rd)
    out = {}
    for row in rd:
        if len(row) >= 2 and row[0].strip() and row[1].strip().isdigit():
            out[row[0].strip().lower()] = int(row[1])
    return out


LISTS = [("NGSL", "NGSL_12_lemmatized_for_research.csv", "NGSL_12_stats.csv", 0, "NGSL #{r}"),
         ("SUP", "SUP_lemmatized.csv", None, 2900, "NGSL 补充"),
         ("NAWL", "NAWL_12_lemmatized_for_research.csv", "NAWL_12_stats.csv", 3000, "NAWL 学术 #{r}"),
         ("TSL", "TSL_12_lemmatized_for_research.csv", "TSL_12_stats.csv", 5000, "TSL 托业 #{r}"),
         ("BSL", "BSL_120_lemmatized_for_research.csv", "BSL_120_stats.csv", 7000, "BSL 商务 #{r}")]
best: dict[str, tuple[int, list[str], str]] = {}
for name, lem_fn, rank_fn, base, fmt in LISTS:
    ranks = read_rank(rank_fn) if rank_fn else {}
    for i, forms in enumerate(read_lemmas(lem_fn)):
        lemma = forms[0].lower()
        r = ranks.get(lemma, i + 1 if not ranks else len(ranks) + 1)
        label = fmt.format(r=r)
        for f in forms:
            f = f.lower()
            key = f
            value = base + r
            cur = best.get(key)
            lab = label if f == lemma else f"{label}（{lemma}）"
            if cur is None:
                best[key] = (value, [lab], {name})
            elif name not in cur[2]:
                best[key] = (min(cur[0], value), cur[1] + [lab], cur[2] | {name})
ngsl_rows = [[k, "freq", {"value": v, "displayValue": "·".join(labs)}] for k, (v, labs, _) in sorted(best.items())]
write_zip(os.path.join(OUT, f"23_Level_NGSL，词条数{len(twin_rows(ngsl_rows))}，NGSL_NAWL_TSL_BSL_CC-BY-SA，自制.zip"), {
    "title": "NGSL 分级", "revision": REV, "format": 3, "frequencyMode": "rank-based",
    "author": "Browne, Culligan & Phillips（Fushi 转换）", "url": "https://www.newgeneralservicelist.com/",
    "attribution": "New General Service List 1.2 / NAWL 1.2 / TOEIC Service List 1.2 / Business Service List 1.20, "
                   "Browne, C., Culligan, B. & Phillips, J., CC BY-SA 4.0 https://www.newgeneralservicelist.com/",
    "sourceLanguage": "en", "targetLanguage": "en",
    "description": "NGSL 系列词表：NGSL（约 2800 个基础核心词，覆盖一般文本约 92%）、NAWL（学术）、TSL（托业）、BSL（商务）、"
                   "NGSL 补充词（星期、月份、数字等）。数值：NGSL 1～2809 按 SFI 排名；补充 2900；NAWL 3000+；TSL 5000+；BSL 7000+；"
                   "屈折形显示「（原形）」。许可 CC BY-SA 4.0。"},
    {"term_meta_bank": twin_rows(ngsl_rows)})

# ---------------------------------------------------------------- IPA
ipa: dict[str, list[dict]] = collections.defaultdict(list)
for fn, tag in (("en_UK.txt", "英"), ("en_US.txt", "美")):
    for ln in open(os.path.join(DL, "ipa", fn), encoding="utf-8"):
        if "\t" not in ln:
            continue
        w, prons = ln.rstrip("\n").split("\t", 1)
        for p in prons.split(","):
            p = p.strip()
            if not p:
                continue
            seen = next((t for t in ipa[w] if t["ipa"] == p), None)
            if seen:
                if tag not in seen["tags"]:
                    seen["tags"].append(tag)
            else:
                ipa[w].append({"ipa": p, "tags": [tag]})
ipa_rows = [[w, "ipa", {"reading": w, "transcriptions": t}] for w, t in sorted(ipa.items())]
extra = []
keys = set(ipa)
for w, _, d in ipa_rows:
    if "'" in w and w.replace("'", "’") not in keys:
        extra.append([w.replace("'", "’"), "ipa", {"reading": w.replace("'", "’"), "transcriptions": d["transcriptions"]}])
ipa_rows += extra
write_zip(os.path.join(OUT, f"24_IPA_读音，词条数{len(ipa_rows)}，ipa-dict_英音美音_MIT，自制.zip"), {
    "title": "英语 IPA 读音", "revision": REV, "format": 3,
    "author": "open-dict-data/ipa-dict（Fushi 转换）", "url": "https://github.com/open-dict-data/ipa-dict",
    "attribution": "ipa-dict (MIT License) https://github.com/open-dict-data/ipa-dict ; en_US 源自 CMUdict",
    "sourceLanguage": "en", "targetLanguage": "en",
    "description": "英语单词的 IPA 音标（英音 en_UK 约 6.5 万词、美音 en_US 约 12.6 万词），同一读音英美共用时标两个标签。"},
    {"term_meta_bank": ipa_rows},
    [["英", "dialect", 0, "英式读音（en_UK）", 0], ["美", "dialect", 0, "美式读音（en_US，源自 CMUdict）", 0]])
