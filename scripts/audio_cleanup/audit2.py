import sys, sqlite3, random, subprocess, re, collections, time
from concurrent.futures import ThreadPoolExecutor
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
t0 = time.time()
db = sqlite3.connect("file:D:/smb/english_audio_us_uk.db?mode=ro", uri=True, check_same_thread=False)
q = lambda s, *a: db.execute(s, a).fetchall()
E = q("select id, expression, source, speaker, display, file from entries")
A = q("select id, file, source, length(data), hex(substr(data,1,3)) from android")
print(f"loaded entries {len(E)} android {len(A)}  {time.time()-t0:.0f}s")
print("indexes", [r[0] for r in q("select name from sqlite_master where type='index'")], "freelist", q("pragma freelist_count")[0])
print("== entries by source/speaker")
c = collections.Counter((s, sp) for _, _, s, sp, _, _ in E)
for k in sorted(c): print("  ", k, c[k])
afs = {(f, s) for _, f, s, _, _ in A}; af = {f for _, f, _, _, _ in A}
efs = {(f, s) for *_, s, _, _, f in [(0,0,x[2],0,0,x[5]) for x in E]}
print("orphan entries (file+source)", sum((f, s) not in afs for _, _, s, _, _, f in E), " (file only)", sum(f not in af for *_, f in E))
print("unused audio", collections.Counter(s for _, f, s, _, _ in A if (f, s) not in efs))
print("dup audio (file,source)", sum(v > 1 for v in collections.Counter((f, s) for _, f, s, _, _ in A).values()))
print("dup entries", sum(v > 1 for v in collections.Counter((e, s, f) for _, e, s, _, _, f in E).values()))
print("small <1500B", collections.Counter(s for _, _, s, n, _ in A if n < 1500))
print("non-mp3 header", collections.Counter(s for _, _, s, _, h in A if not (h.startswith("494433") or h.startswith("FF"))))
print("speaker mismatch", collections.Counter((s, sp) for _, _, s, sp, _, _ in E if (("美音" in s or "US" in s) and sp != "US") or (("英音" in s or "UK" in s) and sp != "UK")))
bad = collections.Counter(); ex = collections.defaultdict(list)
P = [("pipe", r"\|"), ("edge-space", r"^\s|\s$"), ("double-space", r"\s\s"), ("curly-quote", r"[‘’“”]"),
     ("sup-digit", r"[¹²³⁴⁵⁶⁷⁸⁹⁰]"), ("stress-mark", r"[ˈˌ·]"), ("brackets", r"[()\[\]<>]"), ("no-letter", r"^[^A-Za-z]*$"),
     ("non-latin", r"[^\x00-\x7F\u00C0-\u024F‘’]")]
for _, e, s, *_ in E:
    for n, p in P:
        if re.search(p, e or ""):
            bad[(n, s)] += 1
            if len(ex[n]) < 8: ex[n].append(e)
print("== expression problems")
for k in sorted(bad): print("  ", k, bad[k])
print("  examples", dict(ex))
print("display samples", {s: d for _, _, s, _, d, _ in E})
print(f"== decode sample  {time.time()-t0:.0f}s")
random.seed(1)
by = collections.defaultdict(list)
for i, f, s, _, _ in A: by[s].append((i, f))
def check(item):
    i, f = item
    data = db.execute("select data from android where id=?", (i,)).fetchone()[0]
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"], input=data, capture_output=True)
    dur = len(r.stdout) / 16000
    peak = max((abs(int.from_bytes(r.stdout[k:k+2], "little", signed=True)) for k in range(0, len(r.stdout), 200)), default=0)
    if r.returncode or r.stderr.strip() or dur < 0.2 or dur > 15 or peak < 300:
        return (f, round(dur, 2), peak, r.stderr.decode(errors="ignore").strip()[:60])
with ThreadPoolExecutor(16) as ex_:
    for s in sorted(by):
        smp = random.sample(by[s], min(400, len(by[s])))
        fails = [x for x in ex_.map(check, smp) if x]
        print("  ", s, "sampled", len(smp), "fails", len(fails), fails[:4])
print(f"done {time.time()-t0:.0f}s")
