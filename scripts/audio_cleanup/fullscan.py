import sys, sqlite3, subprocess, tempfile, time, array, os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
t0 = time.time()
db = sqlite3.connect("file:D:/smb/english_audio_us_uk.db?mode=ro", uri=True)
ids = [r[0] for r in db.execute("select id from android order by id")]
print("total", len(ids))
import numpy as np
def stats(raw):
    a = np.abs(np.frombuffer(raw[: len(raw) // 160 * 160], dtype=np.int16).astype(np.int32))
    if not a.size: return len(raw) / 16000, 0, 0.0
    w = a.reshape(-1, 80).max(axis=1)
    peak = int(w.max())
    return len(raw) / 16000, peak, float((w > max(300, peak // 20)).sum()) * 0.01  # 10 ms windows above 5 % of peak
def batch(chunk):
    out = []
    with tempfile.TemporaryDirectory() as d:
        cmd = ["ffmpeg", "-v", "error", "-y"]
        for i, (_, _, _, b) in enumerate(chunk):
            Path(d, f"{i}.mp3").write_bytes(b); cmd += ["-i", f"{i}.mp3"]
        for i in range(len(chunk)):
            cmd += ["-map", f"{i}:a", "-ac", "1", "-ar", "8000", "-f", "s16le", f"{i}.raw"]
        subprocess.run(cmd, cwd=d, capture_output=True)
        for i, (rid, f, s, _) in enumerate(chunk):
            p = Path(d, f"{i}.raw")
            dur, peak, act = stats(p.read_bytes()) if p.exists() else (0.0, 0, 0.0)
            if dur < 0.2 or peak < 500 or act < 0.08 or dur > 12:
                out.append((rid, f, s, round(dur, 2), peak, round(act, 2)))
    return out
bad = []
with ThreadPoolExecutor(20) as ex, open("fullscan.tsv", "w", encoding="utf-8") as fo:
    for start in range(0, len(ids), 16384):
        part = ids[start:start + 16384]
        rows = db.execute(f"select id, file, source, data from android where id between ? and ?", (part[0], part[-1])).fetchall()
        chunks = [rows[i:i + 64] for i in range(0, len(rows), 64)]
        for res in ex.map(batch, chunks):
            for r in res:
                bad.append(r); fo.write("\t".join(map(str, r)) + "\n")
        fo.flush()
        print(f"{start + len(part)}/{len(ids)} flagged {len(bad)}  {time.time()-t0:.0f}s")
print("done", len(bad))
