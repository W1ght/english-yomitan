import sys, sqlite3, re
sys.stdout.reconfigure(encoding="utf-8")
db = sqlite3.connect("D:/smb/english_audio_us_uk.db", timeout=600)
cols = "expression, reading, source, speaker, display, file"
n = {}
# 1. OALD headwords glued with the syllable dots: thea·bove -> the above
def unglue(e):
    m = re.match(r"(?i)^(the|a)(.+)$", e)
    if e.lower().startswith("jerome kje"): return e[:8] + ". " + e[8] + e[9:].replace("·", "")  # Jerome KJe·rome -> Jerome K. Jerome
    return f"{m.group(1)} {m.group(2).replace('·', '')}" if m else e.replace("·", "")
rows = db.execute("select id, expression from entries where expression like '%·%'").fetchall()
for i, e in rows: db.execute("update entries set expression=? where id=?", (unglue(e), i))
n["unglued"] = len(rows); print("sample", [(e, unglue(e)) for _, e in rows[:6]])
# 2. Cambridge stems with a '|' marker
n["pipe"] = db.execute("update entries set expression=replace(expression,'|','') where expression like '%|%'").rowcount
# 3./4./5. add plain twins for curly apostrophes, trademark signs and OALD nicknames ('Baby Face'Nelson)
def twin(e):
    t = e.replace("’", "'").replace("‘", "'").replace("™", "").replace("®", "").strip()
    t = re.sub(r"^'([^']+)' ?(?=\S)", r"\1 ", t)
    return re.sub(r"\s+", " ", t)
have = {r[0] for r in db.execute("select distinct expression from entries")}
added = 0
for row in db.execute(f"select {cols} from entries where expression glob '*[’‘™®]*' or expression glob '''*''*'").fetchall():
    t = twin(row[0])
    if t != row[0] and t not in have or (t != row[0] and t in have and not db.execute("select 1 from entries where expression=? and source=? and file=?", (t, row[2], row[5])).fetchone()):
        db.execute(f"insert into entries ({cols}) values (?,?,?,?,?,?)", (t, *row[1:])); added += 1
n["twins"] = added
db.commit()
print(n)
print(db.execute("select count(*) from entries where expression like '%·%' or expression like '%|%'").fetchone())
for w in ("the above", "a couple", "Adam's apple", "7-Eleven", "Baby Face Nelson", "Google", "ain't"):
    print(w, db.execute("select group_concat(distinct source) from entries where expression=?", (w,)).fetchone())
