import sys, sqlite3, collections
sys.stdout.reconfigure(encoding="utf-8")
rows = [l.rstrip("\n").split("\t") for l in open("fullscan.tsv", encoding="utf-8")]
bad = [r for r in rows if int(r[4]) < 500 or float(r[3]) < 0.1 or float(r[3]) >= 12]
print("to delete", len(bad), collections.Counter(r[2] for r in bad))
db = sqlite3.connect("D:/smb/english_audio_us_uk.db", timeout=600)
ne = 0
for rid, f, s, *_ in bad:
    ne += db.execute("delete from entries where file=? and source=?", (f, s)).rowcount
    db.execute("delete from android where id=?", (int(rid),))
db.commit()
print("entries removed", ne)
q = lambda s: db.execute(s).fetchall()
print("orphans", q("select count(*) from entries e where not exists (select 1 from android a where a.file=e.file and a.source=e.source)"))
print("quick_check", q("pragma quick_check"))
for r in q("select source, count(*), count(distinct expression) from entries group by 1"): print(r)
