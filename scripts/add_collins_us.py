"""Usage: python add_collins_us.py <audio-db> <CCAA23.E-dir>

Add US audio from Collins COBUILD Advanced American (Monokakido CCAA23.E) to the audio db, in place."""
import sys, re, sqlite3
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
DB, D = sys.argv[1], sys.argv[2].rstrip("/\\") + "/"
sys.argv = ["x", "", "", ""]  # build_audio_db parses argv at import; only its helpers are used here
import build_audio_db as b
from mdict_utils.base.readmdict import MDX, MDD
from lxml import html as lhtml
US = re.compile(r"^audio/(en_us_|EN-US)")
links = {}
for k, v in MDX(D + "CCAA23.E.mdx").items():
    if v.startswith(b"@@@") or b"sound://" not in v:
        continue
    tree = lhtml.fromstring(re.sub(rb"<svg.*?</svg>", b"", v, flags=re.S).decode("utf-8", "replace"))
    hw, ipa = None, ""
    for el in tree.iter():
        if not isinstance(el.tag, str):
            continue
        tag = el.get("data-monokakido-tag")
        if tag in ("hw", "infl"):
            hw = b.clean_hw(((el.text or "") if tag == "infl" else el.text_content()).replace("|", "")); ipa = ""
        elif tag == "pron":
            ipa = re.sub(r"\s+", " ", el.text_content()).strip()
        elif el.tag == "a" and (el.get("href") or "").startswith("sound://") and hw:
            f = el.get("href")[8:]
            if not US.match(f):
                continue
            for h in hw:
                l = links.setdefault(f, [])
                if (h, ipa) not in l:
                    l.append((h, ipa))
print("files", len(links), "entries", sum(map(len, links.values())), flush=True)
want = {"\\" + f.replace("/", "\\"): f for f in links}
blobs = {}
for mdd in ("CCAA23.E.1.mdd", "CCAA23.E.mdd"):
    for k, v in MDD(D + mdd).items():
        f = want.get(k.decode("utf-8", "replace"))
        if f and f not in blobs:
            blobs[f] = v
print("blobs", len(blobs), flush=True)
names = sorted(blobs)
mp3s = b.transcode([blobs[f] for f in names], "aac")
db = sqlite3.connect(DB)
db.execute("DELETE FROM entries WHERE file LIKE 'collins_us/%'")
db.execute("DELETE FROM android WHERE file LIKE 'collins_us/%'")
ok = bad = 0
for f, mp3 in zip(names, mp3s):
    if not mp3:
        bad += 1; continue
    mf = "collins_us/" + f.split("/")[-1].rsplit(".", 1)[0] + ".mp3"
    db.execute("INSERT INTO android (file, source, data) VALUES (?,?,?)", (mf, "Collins 美音", mp3))
    for h, ipa in links[f]:
        db.execute("INSERT INTO entries (expression, reading, source, speaker, display, file) VALUES (?,?,?,?,?,?)",
                   (h, None, "Collins 美音", "US", f"US: /{ipa}/" if ipa else "US", mf))
    ok += 1
db.commit()
print("ok", ok, "failed", bad)
for r in db.execute("select source, count(*), count(distinct expression) from entries where source like 'Collins%' group by source"):
    print(r)
print(db.execute("pragma quick_check").fetchone())
print(db.execute("select count(*) from entries e where not exists (select 1 from android a where a.file=e.file)").fetchone())
for r in db.execute("select expression, display, file from entries where source='Collins 美音' and expression in ('schedule','tomato','water')"):
    print(r)
