"""Parse the structured headline of LH7 / KNEJ6 idiom entries into matchable variants."""
import re
import unicodedata

PLACEHOLDER = {"a person", "a thing", "he", "she", "it", "etc.", "etc", "…", "～", "...", "sb", "sth", "a"}
ARTICLES = {"a", "an", "the"}


def strip_marks(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", s)


def flatten(node, out: list, italic: bool = False) -> None:
    """Flatten a headline node; glabel / rank spans dropped, italic placeholders wrapped in {}."""
    if isinstance(node, str):
        out.append("{" + node + "}" if italic else node)
        return
    if isinstance(node, list):
        for x in node:
            flatten(x, out, italic)
        return
    if not isinstance(node, dict):
        return
    data = node.get("data") or {}
    if "glabel" in data or "rank" in data or "slabel" in data:
        return
    tag = node.get("tag")
    is_italic = tag == "i"
    if "pro_n" in data or "pro-n" in data:
        txt = []
        flatten(node.get("content"), txt)
        t = "".join(txt)
        if t in ("…'s", "...'s", "~'s", "～'s"):
            t = "one's"
        out.append(t if strip_marks(t).lower() in ("one's", "oneself", "one") else "{" + t + "}")
        return
    if "content" in node:
        flatten(node["content"], out, italic or is_italic)


def find_headline(gloss) -> object | None:
    """First node whose data marks it as the subheadword."""
    stack = [gloss]
    while stack:
        n = stack.pop(0)
        if isinstance(n, list):
            stack[0:0] = n
        elif isinstance(n, dict):
            d = n.get("data") or {}
            if "subheadword" in d:
                return n
            if "content" in n:
                stack.insert(0, n["content"])
    return None


def tokenize(s: str) -> list[str]:
    s = s.replace("［", "[").replace("］", "]").replace("（", "(").replace("）", ")").replace("」", "")
    s = re.sub(r"([A-Za-z]+)\(([a-z]{1,4})\)", r" []", s)
    s = re.sub(r"[!?.。]+(?=\s|$|[\])＝])", "", s)
    toks = re.findall(r"\{[^}]*\}|[\[\](),＝「]|[^\s\[\](),＝{}「]+", s)
    return toks


def parse_seq(toks: list[str], i: int, stop: set[str]) -> tuple[list, int]:
    seq = []
    while i < len(toks) and toks[i] not in stop:
        t = toks[i]
        if t == "(":
            sub, i = parse_seq(toks, i + 1, {")"})
            seq.append(("opt", sub))
            i += 1
        elif t == "[":
            alts, cur = [], []
            i += 1
            while i < len(toks) and toks[i] != "]":
                if toks[i] == ",":
                    alts.append(cur)
                    cur = []
                    i += 1
                    continue
                sub, i = parse_seq(toks, i, {",", "]"})
                cur += sub
            alts.append(cur)
            marks = [k for k, it in enumerate(seq) if it[0] == "mark"]
            if marks:
                m = marks[-1]
                base = seq[m + 1:]
                del seq[m:]
                seq.append(("choice", [base] + alts))
            else:
                seq.append(("alt", alts))
            i += 1
        elif t == "「":
            seq.append(("mark", None))
            i += 1
        elif t in (")", "]", ","):
            i += 1
        else:
            seq.append(("w", t))
            i += 1
    return seq, i


def expand(seq: list, cap: int = 32) -> list[list[str]]:
    outs = [[]]
    for kind, val in seq:
        if kind == "mark":
            continue
        if kind == "choice":
            outs = [o + s for alt in val for s in expand(alt, cap) for o in outs]
        elif kind == "w":
            outs = [o + [val] for o in outs]
        elif kind == "opt":
            subs = expand(val, cap)
            outs = [o + s for o in outs for s in subs] + outs
        elif kind == "alt":
            new = list(outs)
            for alt in val:
                for s in expand(alt, cap):
                    for o in outs:
                        if not o or not s:
                            continue
                        k = 1
                        if len(s) >= 2 and s[0].lower() in ARTICLES and len(o) >= 2 and o[-2].lower() in ARTICLES:
                            k = 2
                        new.append(o[:-k] + s)
            outs = new
        outs = outs[:cap]
    return outs


def clean(words: list[str]) -> str | None:
    ws = []
    for w in words:
        if w.startswith("{"):
            inner = w[1:-1].strip()
            if inner in ("one's", "oneself"):
                ws.append(inner)
                continue
            ws.append("\x00")  # placeholder
        elif w in ("…", "～", "...", "etc.", "etc"):
            ws.append("\x00")
        else:
            ws.append(w)
    while ws and ws[-1] == "\x00":
        ws.pop()
    while ws and ws[0] == "\x00":
        ws.pop(0)
    ws = [w for w in ws if w != "\x00"]
    s = " ".join(ws)
    s = re.sub(r"\s+([,;:])", r"\1", s).strip(" ,;:")
    if not s or not re.search("[A-Za-z]", s):
        return None
    return s


def variants(gloss) -> list[str]:
    h = find_headline(gloss)
    if h is None:
        return []
    out = []
    flatten(h.get("content"), out)
    text = strip_marks("".join(out))
    text = re.sub(r"\}\{", "} {", text)
    res, seen = [], set()
    text = re.sub(r"[?!.]\s*,\s*", "＝", text)
    for part in text.split("＝"):
        seq, _ = parse_seq(tokenize(part), 0, set())
        for ws in expand(seq):
            v = clean(ws)
            if v and v not in seen:
                seen.add(v)
                res.append(v)
    return res
