"""Fix broken headwords in the optimized English dicts. Usage: python fix_heads.py <scratch> <src.zip> <out_dir> [--dry]"""
import collections
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, sys.argv[1])
from headparse import variants  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT_DIR = sys.argv[2], sys.argv[3]
DRY = "--dry" in sys.argv
CJK = re.compile(r"[぀-ヿ一-鿿]")
OK_ALIAS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ,'’.\-&!?]*$")
BANK_LIMIT = 12_000_000
st = collections.Counter()
samples = collections.defaultdict(list)


def note(k: str, v) -> None:
    st[k] += 1
    if len(samples[k]) < 8:
        samples[k].append(v)


def is_redirect(g) -> bool:
    return isinstance(g, list) and bool(g) and all(isinstance(x, list) for x in g)


def napos(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def twins(v: str) -> list[str]:
    out = [v]
    if "'" in v:
        out.append(v.replace("'", "’"))
    return out


zin = zipfile.ZipFile(SRC)
names = zin.namelist()
idx = json.loads(zin.read("index.json").decode("utf-8-sig"))
title = idx["title"]
rows = []
for n in sorted((n for n in names if n.startswith("term_bank")), key=lambda x: int(re.findall(r"\d+", x)[0])):
    rows += json.loads(zin.read(n).decode("utf-8-sig"))
keys = collections.Counter(r[0] for r in rows)

rename = {}  # old head -> new head (for retargeting redirects)
drop_terms: set[str] = set()
alias_new: list[list] = []

# ---- manual fixes -------------------------------------------------------------
MANUAL_RENAME = {
    "COBUILD8": {"lasagne ,lasagnes,lasagna": "lasagne",
                 "landscape gardener ,landscape gardeners,landscape architect, landscaper": "landscape gardener"},
    "OALD 10": {"what's eating him,?": "what's eating him", "what’s eating him,?": "what’s eating him",
                "what somebody says,goes": "what somebody says, goes"},
}
MANUAL_ALIAS = {
    "COBUILD8": {"lasagne": ["lasagna"], "landscape gardener": ["landscape architect", "landscaper"]},
    "LDOCE5++ (LM5pp)": {"conservative with a small ‘c’/democrat with a small ‘d’ etc":
                         ["conservative with a small c", "democrat with a small d"]},
}
MANUAL_DROP = {
    "OALD 10": {"per莽eivable", "less,…", "the less,…"},
    "LDOCE5++ (LM5pp)": {"conservative with a small ‘c' with a small", "conservative with a small ‘c' with a small ‘d'",
                         "conservative with a small ‘democrat with a small ‘d'",
                         "conservative with a small democrat with a small ‘d'"},
}
tkey = "OALD 10" if title.startswith("OALD 10") else title
man_rename = MANUAL_RENAME.get(tkey, {})
man_alias = MANUAL_ALIAS.get(tkey, {})
drop_terms |= MANUAL_DROP.get(tkey, set())

out_rows = []
for r in rows:
    term = r[0]
    if term in drop_terms:
        note("dropped_manual", term)
        continue
    new = term
    if term in man_rename:
        new = man_rename[term]
    elif term.startswith("court/kɔːʳt/"):
        new = "court"
        r[3] = r[3] or "v"
    # mixed quotes ‘x' -> ‘x’
    if re.search(r"‘[^’']*'", new):
        new = re.sub(r"‘([^’']*)'", r"‘\1’", new)
    # stray space before comma
    if re.search(r"[A-Za-z’'] ,", new) and title.startswith("OALD"):
        new = re.sub(r" ,", ",", new)
    if new != term:
        note("renamed_manual", (term[:60], new))
        rename[term] = new
        r[0] = new
    out_rows.append(r)
rows = out_rows

# ---- structured-headline repair (LH7 / KNEJ6) -----------------------------------
if title.startswith(("ライトハウス", "新英和")):
    keys = collections.Counter(r[0] for r in rows)
    gloss_heads = collections.defaultdict(set)
    for r in rows:
        if not is_redirect(r[5]):
            gloss_heads[json.dumps(r[5], ensure_ascii=False)].add(r[0])
    out_rows = []
    for r in rows:
        term = r[0]
        if is_redirect(r[5]):
            if CJK.search(term) and re.search("[A-Za-z]", term):
                note("dropped_cjk_alias", term)
                continue
            out_rows.append(r)
            continue
        if " " not in term or not re.search("[A-Za-z]", term):
            out_rows.append(r)
            continue
        V = [v for v in variants(r[5]) if OK_ALIAS.match(v) and 2 <= len(v.split()) <= 14]
        if not V:
            out_rows.append(r)
            continue
        head = term
        if term not in V:
            same = [v for v in V if napos(v) == napos(term)]
            vocab = {napos(w) for v in V for w in v.split()} | {"s", "one", "ones"}
            merged = all(napos(w) in vocab for w in re.sub(r"[぀-ヿ一-鿿]+", " ", term).split()
                         if napos(w))
            broken = bool(CJK.search(term)) or bool(same) or merged
            if broken:
                new = same[0] if same else V[0]
                g = json.dumps(r[5], ensure_ascii=False)
                if new in gloss_heads[g] and new != term:
                    note("dropped_merged_dup", (term[:70], new))
                    rename[term] = new
                    continue
                note("renamed_" + ("apos" if same else "merged"), (term[:70], new))
                rename[term] = new
                head = r[0] = new
        for v in V:
            if v == head:
                continue
            for t in twins(v):
                if t not in keys:
                    keys[t] += 1
                    alias_new.append([t, "", "", r[3], 0, [[head, []]], 0, ""])
                    note("alias_variant", (t, head))
        out_rows.append(r)
    rows = out_rows

# manual aliases
for target, als in man_alias.items():
    for a in als:
        if a not in keys:
            alias_new.append([a, "", "", "n", 0, [[target, []]], 0, ""])
            note("alias_manual", (a, target))

# retarget redirects pointing at renamed heads; drop redirects whose target vanished


def resolve(t: str) -> str:
    seen = 0
    while t in rename and seen < 5:
        t, seen = rename[t], seen + 1
    return t


final = []
seen_full = set()
for r in rows + alias_new:
    if is_redirect(r[5]):
        new_g = []
        for g in r[5]:
            if isinstance(g[0], str) and g[0] in rename:
                note("retargeted", (r[0][:50], g[0][:50], resolve(g[0])[:50]))
                g = [resolve(g[0])] + g[1:]
            new_g.append(g)
        r[5] = new_g
        if all(g[0] == r[0] for g in r[5] if isinstance(g[0], str)):
            note("dropped_self_redirect", r[0])
            continue
    k = json.dumps(r[:6], ensure_ascii=False)
    if k in seen_full:
        st["dropped_dup"] += 1
        continue
    seen_full.add(k)
    final.append(r)

print(title, "rows", len(rows), "->", len(final), dict(st))
for k, v in samples.items():
    print("  ", k, v)
if DRY:
    sys.exit(0)

idx["revision"] = re.sub(r"\+fushi\d+$", "", idx.get("revision", "")) + "+fushi20261208"
idx["description"] = (idx.get("description") or "") + \
    f"；2026-12-08 修坏词头：改名 {st['renamed_merged'] + st['renamed_apos'] + st['renamed_manual']} 条、" \
    f"补变体别名 {st['alias_variant'] + st['alias_manual']} 条"
os.makedirs(OUT_DIR, exist_ok=True)
dst = os.path.join(OUT_DIR, os.path.basename(SRC))
zo = zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED)
for n in names:
    if n.startswith("term_bank"):
        continue
    if n == "index.json":
        zo.writestr(n, json.dumps(idx, ensure_ascii=False, indent=1))
    else:
        zo.writestr(zin.getinfo(n), zin.read(n))
bank, size, no = [], 0, 1
for r in final:
    b = len(json.dumps(r, ensure_ascii=False).encode("utf-8")) + 1
    if bank and size + b > BANK_LIMIT:
        zo.writestr(f"term_bank_{no}.json", json.dumps(bank, ensure_ascii=False, separators=(",", ":")))
        bank, size, no = [], 0, no + 1
    bank.append(r)
    size += b
if bank:
    zo.writestr(f"term_bank_{no}.json", json.dumps(bank, ensure_ascii=False, separators=(",", ":")))
zo.close()
print("wrote", dst, "banks", no)
