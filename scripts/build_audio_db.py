"""Build an English-only local-audio database (Local Audio Server for Yomitan `android.db` schema).

Usage: python build_audio_db.py <old-db> <new-db> <CED24-dir> [<5in1 Sound-dir>]

* OALD10 US / UK rows and blobs are copied from an existing mixed database (<old-db>).
* Collins English Dictionary (Monokakido CED24.E) audio is extracted from the MDX/MDD:
  every `sound://` link is attributed to the nearest preceding headword (`hw`) or
  inflected form (`infl`), with the nearest preceding IPA (`pron`) as display text.
  Foreign-language recordings (fr_, de_, la_ ...) are skipped; AAC is transcoded to MP3.
* Optional: "5 in 1 English Pronunciation Dictionary" (Sound.mdx/.mdd, FreeMdict) adds
  Cambridge EPD18, Longman LPD3, Merriam-Webster (US/UK) and Vocabulary.com (US); its
  Collins links (same recording ids as CED) only supply the AmE marks that split Collins
  into US and UK. Speex is transcoded to MP3.
"""
import re
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lxml import html as lhtml
from mdict_utils.base.readmdict import MDD, MDX

sys.stdout.reconfigure(encoding="utf-8")
OLD, NEW, CED = sys.argv[1], sys.argv[2], Path(sys.argv[3])
FIVE = Path(sys.argv[4]) if len(sys.argv) > 4 else None
COLLINS = {"UK": "Collins 英音", "US": "Collins 美音"}
ACCENT = {"UK": "英音", "US": "美音"}
FIVE_SRC = [  # (img substring, source name, speaker)
    ("uk_sound_CEPD18", "Cambridge EPD18", "UK"), ("us_sound_CEPD18", "Cambridge EPD18", "US"),
    ("UK_LPD3", "Longman LPD3", "UK"), ("US_LPD3", "Longman LPD3", "US"),
    ("snd_uk", "Merriam-Webster", "UK"), ("snd_us", "Merriam-Webster", "US"),
    ("VUS", "Vocabulary.com", "US"),
]
ENGLISH_LABELS = {"English", "Scottish", "British", "Brit", "Irish", "Welsh English", "Australian", "Canadian"}
FOREIGN = re.compile(r"^audio/(?!en_)[a-z]{2}_")

SCHEMA = """
CREATE TABLE entries (id integer PRIMARY KEY NOT NULL, expression text NOT NULL, reading text,
                      source text NOT NULL, speaker text, display text, file text NOT NULL);
CREATE TABLE android (id integer PRIMARY KEY NOT NULL, file text NOT NULL, source text NOT NULL, data blob NOT NULL);
"""
INDEXES = """
CREATE INDEX idx_reading ON entries(reading);
CREATE INDEX idx_speaker ON entries(speaker);
CREATE INDEX idx_expr_reading ON entries(expression, reading);
CREATE INDEX idx_reading_speaker ON entries(expression, reading, speaker);
CREATE INDEX idx_all ON entries(expression, reading, source);
CREATE INDEX idx_android ON android(file, source);
"""


def clean_hw(t: str) -> list[str]:
    t = re.sub(r"[¹²³⁴⁵⁶⁷⁸⁹⁰·ˈˌ]", "", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;")
    return [p.strip() for p in t.split(",") if p.strip() and re.search(r"[A-Za-z]", p)]


def collins_links():
    """file -> list of (expression, ipa)"""
    out = {}
    for k, v in MDX(str(CED / "CED24.E.mdx")).items():
        if v.startswith(b"@@@") or b"sound://" not in v:
            continue
        tree = lhtml.fromstring(re.sub(rb"<svg.*?</svg>", b"", v, flags=re.S).decode("utf-8", "replace"))
        hw, ipa, us, foreign = None, "", False, False
        for el in tree.iter():
            if not isinstance(el.tag, str):
                continue
            tag = el.get("data-monokakido-tag")
            if tag in ("hw", "infl"):
                hw = clean_hw((el.text or "") if tag == "infl" else el.text_content())
                ipa = ""
                us = foreign = False
            elif tag == "pronunit":
                us = foreign = False
            elif tag in ("lblang", "lbgramdesc"):
                t = el.text_content().strip()
                if re.search(r"\bUS\b|\bAmer", t):
                    us = True
                elif tag == "lblang" and t not in ENGLISH_LABELS:
                    foreign = True  # French / German ... pronunciation of a loan word or name
            elif tag == "pron":
                ipa = re.sub(r"\s+", " ", el.text or "").strip()
            elif el.tag == "a" and (el.get("href") or "").startswith("sound://") and hw:
                f = el.get("href")[8:]
                if FOREIGN.match(f) or foreign:
                    continue
                if us:
                    CED_US.add(f.split("/")[-1].rsplit(".", 1)[0])
                for h in hw:
                    out.setdefault(f, [])
                    if (h, ipa) not in out[f]:
                        out[f].append((h, ipa))
    return out


CED_US: set[str] = set()
TOKEN = re.compile(r'<i>AmE</i>|<a href="sound://([^"]+)"><img src="([^"]+)"')


def five_links():
    """-> ({mdd key: [(expression, source, speaker)]}, set of Collins ids marked AmE)"""
    out, ame = {}, set()
    for k, v in MDX(str(FIVE / "Sound.mdx")).items():
        expr = k.decode("utf-8", "replace").strip()
        if v.startswith(b"@@@") or not re.search(r"[A-Za-z]", expr):
            continue
        flag = False
        for m in TOKEN.finditer(v.decode("utf-8", "replace")):
            if not m.group(1):
                flag = True
                continue
            f, img = m.group(1), m.group(2)
            if "Collins" in img:
                if flag:
                    ame.add(f.rsplit(".", 1)[0])
            else:
                for sub, src, spk in FIVE_SRC:
                    if sub in img:
                        key = "\\" + f.replace("/", "\\")
                        row = (expr, f"{src} {ACCENT[spk]}", spk)
                        out.setdefault(key, [])
                        if row not in out[key]:
                            out[key].append(row)
                        break
            flag = False
    return out, ame


def to_mp3(data: bytes, fmt: str = "aac") -> bytes:
    # ffmpeg's native speex decoder silently fails on most of these files; libspeex decodes them all
    dec = ["-c:a", "libspeex"] if fmt == "ogg" else []
    r = subprocess.run(["ffmpeg", "-v", "error", *dec, "-f", fmt, "-i", "pipe:0", "-ac", "1", "-b:a", "48k", "-f", "mp3", "pipe:1"],
                       input=data, capture_output=True)
    return r.stdout if r.returncode == 0 and len(r.stdout) > 1000 else b""


def batch_mp3(blobs: list[bytes], fmt: str) -> list[bytes]:
    """Transcode many clips with one ffmpeg process (process start-up dominates on Windows)."""
    dec = ["-c:a", "libspeex"] if fmt == "ogg" else []
    with tempfile.TemporaryDirectory() as d:
        cmd = ["ffmpeg", "-v", "error", "-y"]
        for i, b in enumerate(blobs):
            Path(d, f"{i}.in").write_bytes(b)
            cmd += [*dec, "-f", fmt, "-i", f"{i}.in"]
        for i in range(len(blobs)):
            cmd += ["-map", f"{i}:a", "-ac", "1", "-b:a", "48k", "-f", "mp3", f"{i}.mp3"]
        subprocess.run(cmd, cwd=d, capture_output=True)
        out = []
        for i, b in enumerate(blobs):
            f = Path(d, f"{i}.mp3")
            m = f.read_bytes() if f.exists() else b""
            out.append(m if len(m) > 1000 else to_mp3(b, fmt))  # retry singly on failure
        return out


def transcode(blobs: list[bytes], fmt: str) -> list[bytes]:
    chunks = [blobs[i:i + 64] for i in range(0, len(blobs), 64)]
    with ThreadPoolExecutor(16) as ex:
        return [m for part in ex.map(lambda c: batch_mp3(c, fmt), chunks) for m in part]


def main():
    Path(NEW).unlink(missing_ok=True)
    db = sqlite3.connect(NEW)
    db.executescript(SCHEMA)
    db.execute("ATTACH DATABASE ? AS old", (OLD,))  # read only: nothing is written to it
    db.execute("INSERT INTO entries (expression, reading, source, speaker, display, file) "
               "SELECT expression, reading, source, speaker, display, file FROM old.entries WHERE source LIKE 'OALD10%'")
    db.execute("INSERT INTO android (file, source, data) SELECT file, source, data FROM old.android WHERE source LIKE 'OALD10%'")
    db.commit()
    db.execute("DETACH DATABASE old")
    print("OALD rows", db.execute("select count(*) from entries").fetchone()[0], flush=True)

    five, ame = five_links() if FIVE else ({}, set())
    print("5in1 files", len(five), "collins AmE ids", len(ame), flush=True)
    links = collins_links()
    ame |= CED_US
    print("collins audio files", len(links), "entries", sum(len(x) for x in links.values()), flush=True)
    want = {"\\" + f.replace("/", "\\"): f for f in links}
    blobs = {}
    for k, v in MDD(str(CED / "CED24.E.1.mdd")).items():
        f = want.get(k.decode("utf-8", "replace"))
        if f:
            blobs[f] = v
    print("blobs", len(blobs), flush=True)
    names = sorted(blobs)
    mp3s = transcode([blobs[f] for f in names], "aac")
    n_ok = 0
    for f, mp3 in zip(names, mp3s):
        if not mp3:
            continue
        fid = f.split("/")[-1].rsplit(".", 1)[0]
        spk = "US" if fid in ame else "UK"
        mf = f"collins/{fid}.mp3"
        db.execute("INSERT INTO android (file, source, data) VALUES (?,?,?)", (mf, COLLINS[spk], mp3))
        for h, ipa in links[f]:
            db.execute("INSERT INTO entries (expression, reading, source, speaker, display, file) VALUES (?,?,?,?,?,?)",
                       (h, None, COLLINS[spk], spk, f"{spk}: /{ipa}/" if ipa else spk, mf))
        n_ok += 1
    db.commit()
    del blobs, mp3s
    print("collins files", n_ok, flush=True)
    if five:
        add_five(db, five)
    db.executescript(INDEXES)
    # no VACUUM: nothing is deleted, so there is no free space to reclaim (and it needs a full extra copy on disk)
    db.close()
    c = sqlite3.connect(NEW)
    for r in c.execute("select source, count(*), count(distinct expression) from entries group by source"):
        print(r)
    print(Path(NEW).stat().st_size / 2**20, "MB")


def add_five(db, five):
    n_ok = n_bad = 0
    batch = []

    def flush():
        nonlocal n_ok, n_bad
        mp3s = transcode([v for _, v in batch], "ogg")
        for (key, _), mp3 in zip(batch, mp3s):
            if not mp3:
                n_bad += 1
                continue
            mf = "5in1/" + key.lstrip("\\").replace("\\", "/").rsplit(".", 1)[0] + ".mp3"
            for src in sorted({s for _, s, _ in five[key]}):
                db.execute("INSERT INTO android (file, source, data) VALUES (?,?,?)", (mf, src, mp3))
            for expr, src, spk in five[key]:
                db.execute("INSERT INTO entries (expression, reading, source, speaker, display, file) VALUES (?,?,?,?,?,?)",
                           (expr, None, src, spk, spk, mf))
            n_ok += 1
        db.commit()
        batch.clear()
        print("5in1 done", n_ok, "failed", n_bad, flush=True)

    for k, v in MDD(str(FIVE / "Sound.mdd")).items():
        key = k.decode("utf-8", "replace")
        if key in five:
            batch.append((key, v))
            if len(batch) >= 20000:
                flush()
    if batch:
        flush()


if __name__ == "__main__":
    main()
