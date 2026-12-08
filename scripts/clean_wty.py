"""Remove noisy form-of / alt-of redirects from wty (kaikki) English dictionaries.

Usage: python clean_wty.py <in.zip> <out.zip>
"""
import collections
import json
import re
import sys
import zipfile

from lemminflect import getAllInflections, getAllLemmas
from wordfreq import zipf_frequency

sys.stdout.reconfigure(encoding="utf-8")
SRC, DST = sys.argv[1], sys.argv[2]
BANK_LIMIT = 12_000_000
NOISE_TAGS = {"obsolete", "archaic", "misspelling", "pronunciation-spelling", "rare", "nonstandard", "dated",
              "dialectal", "uncommon", "misconstruction", "deliberate", "proscribed", "hypercorrect", "historical",
              "humorous", "childish", "eye-dialect", "nonce-word", "Internet", "Multicultural-London-English",
              "Scotland", "Ireland", "Northern-England", "Northumbria", "Geordie", "Singlish", "Singapore",
              "Yorkshire", "Scouse", "Cockney", "Appalachia", "African-American-Vernacular", "Southern-US",
              "West-Country", "Wales", "India", "Jamaica", "Philippines", "Nigeria", "South-Africa", "Hong-Kong",
              "Malaysia", "Pakistan", "Newfoundland", "Lancashire", "Liverpool", "Manchester", "Cornwall"}
INFL_TAGS = re.compile(r"plural|past|participle|present|comparative|superlative|gerund|third-person|singular")
st = collections.Counter()
samples = collections.defaultdict(list)
_z: dict[str, float] = {}


def zf(w: str) -> float:
    if w not in _z:
        _z[w] = zipf_frequency(w, "en")
    return _z[w]


def note(k: str, v) -> None:
    st[k] += 1
    if len(samples[k]) < 10:
        samples[k].append(v)


def is_redirect(g) -> bool:
    return isinstance(g, list) and bool(g) and all(
        isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], list) for x in g)


def tags_of(items: list) -> set[str]:
    out = set()
    for x in items:
        for t in x[1]:
            out.update(t.split())
    return out


zin = zipfile.ZipFile(SRC)
names = zin.namelist()
rows = []
for n in sorted((n for n in names if n.startswith("term_bank")), key=lambda x: int(re.findall(r"\d+", x)[0])):
    rows += json.loads(zin.read(n).decode("utf-8-sig"))

# all redirect targets per source term (across rows) for the relative-frequency rule
targets_by_term = collections.defaultdict(set)
lemma_terms = {r[0] for r in rows if not is_redirect(r[5])}
for r in rows:
    if is_redirect(r[5]):
        for x in r[5]:
            targets_by_term[r[0]].add(x[0])

out = []
for r in rows:
    if not is_redirect(r[5]):
        # Very rare short lemmas (runn, lowp, crin ...) collide with deinflections of everyday words
        # (running → runn): such entries only match when typed exactly.
        t = r[0]
        if r[3] and re.fullmatch(r"[a-z]{2,5}", t) and zf(t) < 2.0 and not getAllInflections(t)                 and not getAllLemmas(t):
            r[3] = ""
            note("rare_exact_only", t)
        out.append(r)
        continue
    term = r[0]
    by_target = collections.OrderedDict()
    for x in r[5]:
        by_target.setdefault(x[0], []).append(x)
    kept, exact = [], []
    for target, items in by_target.items():
        tags = tags_of(items)
        reason = None
        if target == term:
            reason = "self"
        elif tags & NOISE_TAGS:
            reason = "noise_tag"
        elif "'" in target and "'" not in term and " " not in term and any(INFL_TAGS.search(t) for x in items for t in x[1]):
            reason = "contraction_infl"  # better → we'll "comparative" (data error)
        elif " " not in term and len(target.split()) >= 3 and term.lower() in target.lower().split():
            reason = "phrase_ellipsis"  # go → go jump in the lake
        else:
            zt, zs = zf(target), zf(term)
            best = max(zf(t) for t in targets_by_term[term])
            regular = term.lower() in (target.lower() + "s", target.lower() + "es")
            if " " not in target and " " not in term and zs >= 3.0 and zt < zs - 1.5:
                reason = "target_much_rarer"
            elif " " not in target and zt < best - 1.5 and zs >= 3.0:
                reason = "weaker_than_sibling"
            elif not regular and any(INFL_TAGS.search(t) for x in items for t in x[1]) and " " not in target and " " not in term:
                infl = {f.lower() for forms in getAllInflections(target.lower()).values() for f in forms}
                if infl and term.lower() not in infl and zs >= 3.0 and zt >= 3.0:
                    reason = "inflection_mismatch"
        if reason:
            note(reason, f"{term} → {target} {sorted(tags)[:3]}")
        elif tags & {"abbreviation", "initialism", "acronym", "clipping"} and re.fullmatch(r"[a-z]{1,3}", term):
            # ly → light year: keep it for a lookup of "ly" itself, but deinflection (lying → ly) must not reach it
            # Fushi follows a redirect whenever the source key matched, whatever the row's rules, so a row
            # that already explains the abbreviation ("Abbreviation of light year") makes the pointer redundant.
            if term in lemma_terms:
                note("short_abbrev_dropped", f"{term} → {target}")
            else:
                exact += items
                note("short_abbrev_exact_only", f"{term} → {target}")
        else:
            kept += items
    if kept:
        r[5] = kept
        out.append(r)
    if exact:
        out.append(r[:3] + [""] + r[4:5] + [exact] + r[6:])
    if not kept and not exact:
        st["rows_dropped"] += 1

print(SRC.split("/")[-1], "rows", len(rows), "->", len(out), dict(st))
for k, v in samples.items():
    print("  ", k, v)

idx = json.loads(zin.read("index.json").decode("utf-8-sig"))
idx["revision"] = idx.get("revision", "") + "+fushi20261208"
for k in ("isUpdatable", "indexUrl", "downloadUrl"):
    idx.pop(k, None)  # a cleaned copy must not be silently replaced by the upstream file on "update"
idx["description"] = (idx.get("description") or "") + \
    f"（Fushi 清理 2026-12-08：去掉古旧 / 拼错 / 网络 / 方言 / 罕见目标等噪声重定向 {sum(v for k, v in st.items() if k not in ('rows_dropped', 'rare_exact_only'))} 处；生僻短词 {st['rare_exact_only']} 条改为仅原形匹配）"
zo = zipfile.ZipFile(DST, "w", zipfile.ZIP_DEFLATED)
for n in names:
    if n.startswith("term_bank"):
        continue
    zo.writestr(n, json.dumps(idx, ensure_ascii=False, indent=1) if n == "index.json" else zin.read(n))
bank, size, no = [], 0, 1
for r in out:
    b = len(json.dumps(r, ensure_ascii=False).encode("utf-8")) + 1
    if bank and size + b > BANK_LIMIT:
        zo.writestr(f"term_bank_{no}.json", json.dumps(bank, ensure_ascii=False, separators=(",", ":")))
        bank, size, no = [], 0, no + 1
    bank.append(r)
    size += b
if bank:
    zo.writestr(f"term_bank_{no}.json", json.dumps(bank, ensure_ascii=False, separators=(",", ":")))
zo.close()
print("wrote", DST)
