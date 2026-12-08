"""Optimize Yomitan term dictionaries (English). Usage: python optimize.py <in.zip> <out.zip>

- part-of-speech `rules` for entries that have none (Yomitan drops deinflected hits on
  rule-less entries, so "running"/"went" never reach them)
- formOf aliases (glossary item [headword, []]) for headwords text can never match:
  slash alternatives, optional (parentheses), trailing sb/sth slots, ", the" inversion,
  ellipsis, curly/straight apostrophe twins, en-dash compounds
- junk headwords removed, whitespace normalised, exact duplicates dropped
- literal HTML tags / entities in text nodes cleaned
- index.json language fields, tag_bank for referenced-but-undefined tags
"""
import collections
import html
import itertools
import json
import os
import re
import sys
import urllib.parse
import zipfile

from lemminflect import getAllInflections, getAllLemmas

sys.stdout.reconfigure(encoding="utf-8")
SRC, DST = sys.argv[1], sys.argv[2]
REV_SUFFIX = "+fushi20261207"

LANG = {  # title -> (source, target)
    "CED24": ("en", "en"),
    "Oxford Collocations Dictionary": ("en", "en"),
    "オックスフォード英語類語辞典": ("en", "ja"),
    "ライトハウス英和辞典 第7版": ("en", "ja"),
    "新英和大辞典 第6版": ("en", "ja"),
}
PLACEHOLDERS = {"sb", "sth", "somebody", "something", "someone", "somewhere", "sb's", "sth's", "somebody's", "something's", "someone's"}
TAG_POS = {"noun": "n", "verb": "v", "adjective": "adj", "adverb": "adv", "phrasal": "v_phr"}
COBUILD_POS = [(re.compile(r"\[(?:PHRASAL VERB|PHR-VERB)"), "v_phr"), (re.compile(r"\[VERB"), "v"),
               (re.compile(r"\[N-|\[NOUN"), "n"), (re.compile(r"\[ADJ|\[COLOR"), "adj"), (re.compile(r"\[ADV"), "adv")]
UPOS_RULE = {"VERB": "v", "NOUN": "n", "ADJ": "adj", "ADV": "adv"}
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
TAG_RE = re.compile(r"</?(?:span|b|i|div|p|font|br)\b[^>]*>", re.I)

st = collections.Counter()


def lem_rules(word: str) -> set[str]:
    w = word.lower()
    out = {UPOS_RULE[u] for u in getAllLemmas(w) if u in UPOS_RULE}  # inflected forms ("ended")
    for upos, rule in UPOS_RULE.items():
        if getAllInflections(w, upos=upos):
            out.add(rule)
    return out


def flat_text(node) -> str:
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return " ".join(flat_text(x) for x in node)
    if isinstance(node, dict):
        return flat_text(node.get("content", "")) + " " + flat_text(node.get("text", ""))
    return ""


def clean_text(node):
    """Strip literal HTML tags/entities and control chars inside text nodes."""
    if isinstance(node, str):
        new = node
        if "<" in new and TAG_RE.search(new):
            new = TAG_RE.sub("", new)
        if "&" in new:
            new = html.unescape(new)
        new = CTRL.sub("", new)
        if new != node:
            st["text_cleaned"] += 1
        return new
    if isinstance(node, list):
        return [clean_text(x) for x in node]
    if isinstance(node, dict):
        d = dict(node)
        if "content" in d:
            d["content"] = clean_text(d["content"])
        if d.get("type") == "text" and "text" in d:
            d["text"] = clean_text(d["text"])
        return d
    return node


def rules_for(term: str, hint: set[str]) -> str:
    toks = term.split()
    if not toks or not re.search(r"[A-Za-z]", term) or term.startswith("-") or term.endswith("-"):
        return ""
    if len(toks) == 1:
        r = set(hint) - {"v_phr"} | lem_rules(term)
        if not r:  # unknown to the lexicon: stay as permissive as the old rule-less entry
            r = {"n"} if term[0].isupper() else {"n", "v", "adj"}
            st["rules_fallback"] += 1
        return " ".join(sorted(r))
    first, last = toks[0], toks[-1]
    r = set()
    if "v_phr" in hint or "v" in hint or (first[0].islower() and "v" in lem_rules(first)):
        r.add("v_phr")
    if "n" in hint or (last.isalpha() and "n" in lem_rules(last)):
        r.add("n")  # en.json: "np" means plural noun, a noun phrase is just "n"
    return " ".join(sorted(r))


def alt_groups(words: list[str]) -> list[list[str]]:
    groups, i = [], 0
    while i < len(words):
        if "/" in words[i]:
            j = i
            while j + 1 < len(words) and "/" in words[j + 1] and words[j].split("/")[-1].lower() in ("a", "an", "the"):
                j += 1
            groups.append([a for a in " ".join(words[i : j + 1]).split("/") if a.strip()])
            i = j + 1
        else:
            groups.append([words[i]])
            i += 1
    return groups


def matchable_forms(head: str) -> set[str]:
    s = head.strip()
    s = re.sub(r"^(?:\.\.\.|…)\s*|\s*(?:\.\.\.|…)$", "", s)
    m = re.match(r"^(.*), (the|a|an)$", s, re.I)
    if m:
        s = f"{m.group(2)} {m.group(1)}"
    s = re.sub(r",?\s+etc\.?(?=\s|$)", "", s)
    if "…" in s or "..." in s or re.search(r"[0-9$£%]", s):
        return set()
    # optional parentheses: with and without each part
    parts = re.split(r"(\([^()]*\))", s)
    opts = [[p] if not p.startswith("(") else ["", p[1:-1]] for p in parts]
    if len(opts) > 1 and sum(1 for o in opts if len(o) > 1) > 3:
        return set()
    out = set()
    for combo in itertools.product(*opts):
        words = " ".join("".join(combo).split()).split()
        if not words:
            continue
        # only phrases have slash alternatives; a/c, s/he, AC/DC, and/or are words in their own right
        groups = alt_groups(words) if len(words) > 1 else [[words[0]]]
        if sum(1 for g in groups if len(g) > 1) and len(list(itertools.islice(itertools.product(*groups), 17))) > 16:
            continue
        for alt in itertools.product(*groups):
            ws = " ".join(alt).split()
            def ph(w: str) -> bool:
                return w.lower().replace("’", "'").strip(",") in PLACEHOLDERS

            while len(ws) > 1 and ph(ws[-1]):
                ws.pop()
            cand = " ".join(ws).strip(" ,")
            if not cand or any(ph(w) for w in ws) or re.search(r"[/()…]", cand):
                continue
            out.add(cand)
    out.discard(head)
    return out


def twin_forms(head: str) -> set[str]:
    out = set()
    if "’" in head or "‘" in head:
        out.add(head.replace("’", "'").replace("‘", "'"))
    elif "'" in head:
        out.add(head.replace("'", "’"))
    if re.search(r"(?<=\w)[‐-―](?=\w)", head):
        out.add(re.sub(r"(?<=\w)[‐-―](?=\w)", "-", head))
    out.discard(head)
    return out


def fix_head(term: str) -> str | None:
    t = re.sub(r"\s+", " ", term).strip()
    if not t:
        return None
    if re.search(r"-topic ", t) or re.match(r"^,", t):
        return None  # LDOCE topic-index / fragment keys: never occur in text
    if len(t) > 80 and ("[" in t or "。" in t):  # COBUILD: a whole entry swallowed into the key
        t = re.split(r"[/(\[]", t)[0].strip()
    if re.search(r"\s/[^/]*$", t) and re.search(r"[ˈˌːəʊ]", t):  # "châteaux /ˈʃætəʊ(z"
        t = t.split(" /")[0].strip()
    t2 = t.replace("ˈ", "").replace("ˌ", "")
    if t2 != t and re.search(r"[A-Za-z]", t2):
        t = t2
    return t or None


zin = zipfile.ZipFile(SRC)
names = zin.namelist()
idx = json.loads(zin.read("index.json").decode("utf-8-sig"))
title = idx["title"]
tags = []
for n in names:
    if n.startswith("tag_bank"):
        tags += json.loads(zin.read(n).decode("utf-8-sig"))
rows = []
for n in sorted(names, key=lambda x: (len(x), x)):
    if n.startswith("term_bank"):
        rows += json.loads(zin.read(n).decode("utf-8-sig"))
st["rows_in"] = len(rows)

had_rules = any(r[3] for r in rows)

# keys that in-dictionary links point at must survive the junk filter (LDOCE5++ links
# "related topic" redirects like "Film-topic film" from 62k places)
link_targets: set[str] = set()


def collect_links(node) -> None:
    if isinstance(node, dict):
        href = node.get("href", "")
        if node.get("tag") == "a" and href.startswith("?"):
            q = urllib.parse.parse_qs(href[1:]).get("query")
            if q:
                link_targets.add(q[0])
        for v in node.values():
            collect_links(v)
    elif isinstance(node, list):
        for v in node:
            collect_links(v)


for r in rows:
    collect_links(r[5])
st["link_targets"] = len(link_targets)

out_rows, seen = [], set()
for r in rows:
    term = r[0] if r[0] in link_targets else fix_head(r[0])
    if term is None:
        st["dropped_junk_head"] += 1
        continue
    if term != r[0]:
        st["head_fixed"] += 1
    r = list(r)
    r[0] = term
    r[5] = clean_text(r[5])
    key = json.dumps(r[:6], ensure_ascii=False, sort_keys=True)
    if key in seen:
        st["dropped_dup"] += 1
        continue
    seen.add(key)
    if not r[3]:
        hint = set()
        for t in (r[2] or "").split():
            if t in TAG_POS:
                hint.add(TAG_POS[t])
        if title == "COBUILD8":
            text = flat_text(r[5])[:400]
            for rx, rule in COBUILD_POS:
                if rx.search(text):
                    hint.add(rule)
        new = rules_for(term, hint)
        if new:
            r[3] = new
            st["rules_added"] += 1
    out_rows.append(r)

# formOf aliases
keys = {r[0] for r in out_rows}
alias_rows = []
for r in list(out_rows):
    head = r[0]
    forms = matchable_forms(head) if re.search(r"[/()…]|\.\.\.|, (the|a|an)$|\b(sb|sth|somebody|something|someone|somewhere)\b|\betc\b", head) else set()
    forms |= {t for f in forms | {head} for t in twin_forms(f)}
    # an alias of a redirect row points straight at that row's target (no two-hop chains)
    g = r[5]
    target = g[0][0] if isinstance(g, list) and g and isinstance(g[0], list) and g[0] and isinstance(g[0][0], str) else head
    for f in sorted(forms):
        if f in keys or not re.search(r"[A-Za-z]", f):
            continue
        keys.add(f)
        alias_rows.append([f, "", "", rules_for(f, set()), 0, [[target, []]], 0, ""])
st["aliases_added"] = len(alias_rows)
out_rows += alias_rows

# tag bank: define every referenced tag
defined = {t[0] for t in tags}
used = collections.Counter(t for r in out_rows for t in ((r[2] or "") + " " + (r[7] or "")).split())
for t in sorted(used):
    if t not in defined:
        cat = "partOfSpeech" if t in ("noun", "verb", "adjective", "adverb", "prefix", "suffix", "interjection", "conjunction", "number", "article", "predeterminer", "auxiliary", "modal", "adj", "singular", "indefinite") else ""
        tags.append([t, cat, 0, "变形 / 重定向条目" if t == "non-lemma" else t, 0])
        st["tags_defined"] += 1

if title in LANG:
    idx.setdefault("sourceLanguage", LANG[title][0])
    idx.setdefault("targetLanguage", LANG[title][1])
idx["revision"] = str(idx.get("revision", "")) + REV_SUFFIX
note = f"Fushi 优化 2026-12-07：补词性 rules {st['rules_added']} 条、可匹配别名 {st['aliases_added']} 条（formOf 重定向）、删垃圾/重复词头 {st['dropped_junk_head'] + st['dropped_dup']} 条、修词头 {st['head_fixed']} 条、清理文本中的 HTML 残留 {st['text_cleaned']} 处"
idx["description"] = (idx.get("description", "") + "\n" + note).strip()

with zipfile.ZipFile(DST, "w", zipfile.ZIP_DEFLATED) as zout:
    zout.writestr("index.json", json.dumps(idx, ensure_ascii=False, indent=1))
    if tags:
        zout.writestr("tag_bank_1.json", json.dumps(tags, ensure_ascii=False))
    # split by size, not row count: Chrome's extension process fails to read a bank
    # much above ~19 MB ("Unknown error" on import), so keep each one well under that
    bank, size, n_bank = [], 0, 0
    for r in out_rows:
        s = len(json.dumps(r, ensure_ascii=False).encode("utf-8")) + 1
        if bank and size + s > 12_000_000:
            n_bank += 1
            zout.writestr(f"term_bank_{n_bank}.json", json.dumps(bank, ensure_ascii=False))
            bank, size = [], 0
        bank.append(r)
        size += s
    if bank:
        n_bank += 1
        zout.writestr(f"term_bank_{n_bank}.json", json.dumps(bank, ensure_ascii=False))
    st["banks"] = n_bank
    for n in names:
        if n == "index.json" or n.startswith(("term_bank", "tag_bank")) or n.endswith("/"):
            continue
        zout.writestr(zin.getinfo(n), zin.read(n))
st["rows_out"] = len(out_rows)
print(os.path.basename(SRC), "had_rules" if had_rules else "no_rules", dict(st))
