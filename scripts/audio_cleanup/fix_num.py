import sys, sqlite3, re
sys.stdout.reconfigure(encoding="utf-8")
db = sqlite3.connect("D:/smb/english_audio_us_uk.db", timeout=600)
cols = "expression, reading, source, speaker, display, file"
def variants(e):
    t = re.sub(r"\s*\(\d{1,2}\)$|\s+\d$", "", e).lstrip("?").strip()      # essay(1) / ?savour(1) / word 2
    t = re.sub(r"^(.*), the$", r"the \1", t)                               # AAA, the -> the AAA
    out = {t}
    m = re.fullmatch(r"([A-Za-z-]+)\(([a-z]{1,3})\)", t)                   # outward(s) -> outward, outwards
    if m: out = {m.group(1), m.group(1) + m.group(2)}
    m = re.fullmatch(r"([A-Z][\w-]+) \([^)]*\)", t)                         # Castro (Ruz) -> Castro
    if m: out = {m.group(1)}
    return out - {e}
added = 0
for row in db.execute(f"select {cols} from entries where expression glob '*[(?]*' or expression glob '* [0-9]' or expression glob '*, the'").fetchall():
    for t in variants(row[0]):
        if t and not db.execute("select 1 from entries where expression=? and source=? and file=?", (t, row[2], row[5])).fetchone():
            db.execute(f"insert into entries ({cols}) values (?,?,?,?,?,?)", (t, *row[1:])); added += 1
db.commit()
print("added", added)
for w in ("essay", "savour", "the AAA", "outwards", "outward", "ABS", "Castro"):
    print(w, db.execute("select group_concat(distinct source) from entries where expression=?", (w,)).fetchone()[0])
