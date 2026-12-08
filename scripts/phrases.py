"""Phrase frequency dict for OALD multiword headwords via Google Books Ngram.

Usage: python phrases.py <English dir> <out dir> <cache.jsonl> [plan]
Value = estimated rank on the single-word Google Books Ngram scale (15_Freq dict),
so it can be compared directly with word ranks.
"""
import glob
import itertools
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile

from lemminflect import getAllInflections

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT, CACHE = sys.argv[1], sys.argv[2], sys.argv[3]
PLAN_ONLY = len(sys.argv) > 4 and sys.argv[4] == "plan"
API = "https://books.google.com/ngrams/json?year_start=2010&year_end=2019&corpus=en&smoothing=0&case_insensitive=true&content="


def load(path: str, prefix: str) -> list:
    zf = zipfile.ZipFile(path)
    rows: list = []
    for n in sorted(zf.namelist()):
        if n.startswith(prefix):
            rows += json.loads(zf.read(n).decode("utf-8-sig"))
    return rows


oald = load(glob.glob(os.path.join(SRC, "OALD10_Yomitan_V3.3.0.zip"))[0], "term_bank")
heads: dict[str, bool] = {}  # headword -> is phrasal verb
for r in oald:
    if " " not in r[0].strip():
        continue
    tags = (r[2] or "").split()
    phr = r[3] == "v_phr"
    heads[r[0]] = heads.get(r[0], False) or phr  # lemma headwords and every redirect key Yomitan can match

PLACE = {"somebody": "*", "something": "*", "somewhere": "*", "sb": "*", "sth": "*",
         "somebody's": "* 's", "something's": "* 's", "one's": "* 's", "oneself": "*"}
NONVERB = set("a an the in on at to of for by with from as and or but not no if so be is it this that what how when where who you your my his her their our its i we they he she there here all any some every each very too more most less up down out off over under after before".split())
GENERIC = {"your": "*", "yourself": "*"}
MAX_ALTS = 60


def split_contractions(s: str) -> str:
    s = re.sub(r"(\w)n't\b", r"\1 n't", s)
    return re.sub(r"(\w)'(s|re|ve|ll|d|m)\b", r"\1 '\2", s)


def real(ws: list[str]) -> int:
    return sum(1 for t in ws if t not in ("*", "'s"))


def fmt(ws: list[str], inf: bool) -> str:
    if inf and "*" not in ws:
        return " ".join([ws[0].lower() + "_INF"] + ws[1:])
    return " ".join(ws)


def chain(ws: list[str], inf: bool):
    """Direct n-gram when possible; otherwise an order-(n-1) Markov chain of n-grams:
    f(w1..wm) ~= f(w1..wn) * prod f(w_k..w_k+n-1) / f(w_k..w_k+n-2)."""
    if len(ws) <= 5 and ws.count("*") <= 1:
        return ((fmt(ws, inf),), ())
    for n in (5, 4, 3):
        if len(ws) < n:
            continue
        wins = [ws[k : k + n] for k in range(len(ws) - n + 1)]
        ovs = [ws[k : k + n - 1] for k in range(1, len(ws) - n + 1)]
        if all(w.count("*") <= 1 and real(w) >= 1 for w in wins + ovs):
            nums = tuple([fmt(wins[0], inf)] + [" ".join(w) for w in wins[1:]])
            return (nums, tuple(" ".join(o) for o in ovs))
    return None


def variants(head: str, phrasal: bool) -> list[tuple]:
    s = head.replace("’", "'").replace("‘", "'")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r",?\s*etc\.?", " ", s)
    s = re.sub(r"[™®©!?.;:\"]", " ", s)  # trademark signs and sentence punctuation
    if re.search(r"[0-9$£€%]", s):
        return []
    raw = s.replace(",", " ").split()
    # a slash group whose last alternative is an article continues into the next
    # slash token: "anything/a lot/much" -> anything | a lot | much
    # (but "somebody/something a/the" stays two groups)
    groups: list[list[str]] = []
    i = 0
    while i < len(raw):
        if "/" in raw[i]:
            j = i
            while j + 1 < len(raw) and "/" in raw[j + 1] and raw[j].split("/")[-1].lower() in ("a", "an", "the"):
                j += 1
            groups.append([a for a in " ".join(raw[i : j + 1]).split("/") if a.strip()])
            i = j + 1
        else:
            groups.append([raw[i]])
            i += 1
    # a trailing object slot ("call for sb") just means "any object": drop it
    while len(groups) > 1 and all(PLACE.get(a.lower()) == "*" for a in groups[-1]):
        groups.pop()
    if not groups or math.prod(len(g) for g in groups) > MAX_ALTS:
        return []
    first_fixed = len(groups[0]) == 1 and " " not in groups[0][0]
    out = set()
    for combo in itertools.product(*groups):
        words = " ".join(combo).split()
        for generic in (True, False):
            w = [PLACE.get(a.lower(), GENERIC.get(a.lower(), a) if generic else a) for a in words]
            ws = re.sub(r"\*( \*)+", "*", split_contractions(" ".join(w))).split()
            if ws.count("*") <= 1:
                break
        if not ws or ws[0] in ("*", "'s") or real(ws) < 2:
            continue  # one real word left = that word's frequency, not the phrase's
        first = ws[0].lower()
        inf = first_fixed and (phrasal or (first not in NONVERB and "VBD" in getAllInflections(first, upos="VERB")))
        c = chain(ws, inf)
        if c:
            out.add(c)
    return sorted(out)


plan = {h: variants(h, p) for h, p in heads.items()}
queries = sorted({q for v in plan.values() for nums, dens in v for q in nums + dens})
n_chain = sum(1 for v in plan.values() if any(d for _, d in v))
print(f"headwords {len(heads)} (phrasal {sum(heads.values())}), with queries {sum(1 for v in plan.values() if v)}, chained {n_chain}, unique queries {len(queries)}")

# anchors: single words from the existing Ngram rank dict
ng = load(glob.glob(os.path.join(SRC, "15_Freq_*.zip"))[0], "term_meta_bank")
by_rank = sorted((r[2], r[0]) for r in ng if r[0].isalpha())
anchor_ranks = sorted({int(round(10 ** (i / 8))) for i in range(0, 44)})
anchors = {}
for ar in anchor_ranks:
    near = [w for rk, w in by_rank if ar <= rk < ar * 1.05 + 3][:3]
    for w in near:
        anchors[w] = next(rk for rk, ww in by_rank if ww == w)
if PLAN_ONLY:
    for h in list(plan)[:: max(1, len(plan) // 40)]:
        print(repr(h), plan[h])
    print("anchors", len(anchors))
    sys.exit()

cache: dict[str, float] = {}
if os.path.exists(CACHE):
    with open(CACHE, encoding="utf-8") as fh:
        for line in fh:
            k, v = json.loads(line)
            cache[k] = v


def fetch(batch: list[str]) -> None:
    url = API + urllib.parse.quote(",".join(batch), safe="")
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = json.load(urllib.request.urlopen(req, timeout=60))
            break
        except Exception as e:  # rate limit / transient
            wait = 30 * (attempt + 1)
            print(f"retry in {wait}s: {e}", flush=True)
            time.sleep(wait)
    else:
        raise SystemExit("ngram api keeps failing")
    got = {}
    for r in data:
        if r.get("parent"):
            continue
        key = r["ngram"].removesuffix(" (All)")
        ts = r.get("timeseries") or [0.0]
        got[key] = sum(ts) / len(ts)
    with open(CACHE, "a", encoding="utf-8") as fh:
        for q in batch:
            v = got.get(q, 0.0)
            cache[q] = v
            fh.write(json.dumps([q, v], ensure_ascii=False) + "\n")


todo = [q for q in list(anchors) + queries if q not in cache]
print(f"todo {len(todo)} queries", flush=True)
for i in range(0, len(todo), 25):
    fetch(todo[i : i + 25])
    if i % 2500 == 0:
        print(f"{i}/{len(todo)}", flush=True)
    time.sleep(1.2)

# calibrate: smooth fit of log(rank) on log(freq) over the anchor words
import numpy as np  # noqa: E402

pts = [(math.log(cache[w]), math.log(rk)) for w, rk in anchors.items() if cache.get(w, 0) > 0]
xs, ys = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
coef = np.polyfit(xs, ys, 2)
lo, hi = xs.min(), xs.max()
d_hi = np.polyval(np.polyder(coef), hi)
rare = ys >= math.log(10000)  # rare end: the quadratic flattens there, use a linear tail
d_lo = np.polyfit(xs[rare], ys[rare], 1)[0]
print("fit", coef, "resid", float(np.sqrt(np.mean((np.polyval(coef, xs) - ys) ** 2))), "slope ends", d_lo, d_hi)
mono = pts


def est_rank(f: float) -> int:
    lf = math.log(f)
    if lf < lo:  # extrapolate linearly below the rarest anchor
        y = np.polyval(coef, lo) + (lf - lo) * d_lo
    elif lf > hi:
        y = np.polyval(coef, hi) + (lf - hi) * d_hi
    else:
        y = np.polyval(coef, lf)
    return max(1, int(round(math.exp(float(y)))))


rows = []
def variant_value(nums: tuple, dens: tuple) -> float:
    v = 1.0
    for q in nums:
        v *= cache.get(q, 0.0)
    for q in dens:
        d = cache.get(q, 0.0)
        if d <= 0:
            return 0.0
        v /= d
    return v


for h, vs in plan.items():
    total = sum(variant_value(n, d) for n, d in vs)
    qs = vs
    if total <= 0:
        continue
    rk = est_rank(total)
    rows.append([h, "freq", {"value": rk, "displayValue": f"≈{rk}"}])
rows.sort(key=lambda r: r[2]["value"])
index = {
    "title": "Ngram 短语", "revision": "2026-12-07", "format": 3, "author": "Fushi 自制",
    "description": "OALD10 多词词头（习语、固定搭配、短语动词）在 Google Books Ngram（en-2019，2010–2019 年，忽略大小写）中的频率，换算成与单词 Ngram 词频（15_Freq）同一标尺的等效排名，显示为「≈排名」。短语动词按全部屈折形合计；somebody / something 用通配符取前 10 种填充合计；/ 分隔的可选写法合计；括号内可省略部分去掉；超过 5 词的按 n-gram 链式估算；查不到的词头不收。",
    "attribution": "Google Books Ngram Viewer (books.google.com/ngrams)",
    "url": "https://books.google.com/ngrams",
    "sourceLanguage": "en", "targetLanguage": "en", "frequencyMode": "rank-based",
}
name = f"20_Freq_短语，词条数{len(rows)}，Google图书Ngram_OALD10短语，自制.zip"
with zipfile.ZipFile(os.path.join(OUT, name), "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("index.json", json.dumps(index, ensure_ascii=False, indent=1))
    for i in range(0, len(rows), 10000):
        zf.writestr(f"term_meta_bank_{i // 10000 + 1}.json", json.dumps(rows[i : i + 10000], ensure_ascii=False))
print("wrote", name, len(rows), "calib points", len(mono))
for h in ["give up", "look forward to", "in spite of", "last but not least", "vote with your feet", "a pain in the ass/butt"]:
    print(h, next((r[2] for r in rows if r[0] == h), "-"))
