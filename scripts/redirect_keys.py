"""Add redirect-target keys to the phrase freq dict. Usage: python redirect_keys.py <freq.zip> <term_dict.zip>..."""
import json, sys, zipfile, os
sys.stdout.reconfigure(encoding="utf-8")
fz = sys.argv[1]
zi = zipfile.ZipFile(fz)
banks = {n: json.loads(zi.read(n)) for n in zi.namelist() if n.startswith("term_meta_bank")}
val = {}
for rows in banks.values():
    for r in rows:
        val.setdefault(r[0], r[2])
targets = {}
for p in sys.argv[2:]:
    z = zipfile.ZipFile(p)
    for n in z.namelist():
        if not n.startswith("term_bank"):
            continue
        for r in json.loads(z.read(n)):
            term, gl = r[0], r[5]
            if term not in val or not isinstance(gl, list):
                continue
            for g in gl:
                t = None
                if isinstance(g, list) and len(g) == 2 and isinstance(g[0], str) and isinstance(g[1], list):
                    t = g[0]
                if t and t != term and t not in val:
                    targets.setdefault(t, {})[term] = val[term]
fanout = {}
for t, src in targets.items():
    for s in src:
        fanout[s] = fanout.get(s, 0) + 1
norm = lambda x: " ".join(x.replace("-", " ").lower().split())
chosen = {}
for t, src in targets.items():
    exact = [v for s, v in src.items() if norm(s) == norm(t)]
    vals = {v["value"] for v in src.values()}
    solo = [v for s, v in src.items() if fanout[s] == 1]
    if exact:
        chosen[t] = exact[0]
    elif len(vals) == 1:
        chosen[t] = next(iter(src.values()))
    elif len(solo) == 1:
        chosen[t] = solo[0]
new = [[t, "freq", v] for t, v in sorted(chosen.items())]
print("ambiguous skipped", len(targets) - len(chosen))
print("added", len(new), new[:6])
banks[f"term_meta_bank_{len(banks) + 1}.json"] = new
out = fz + ".tmp"
zo = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)
for n in zi.namelist():
    if n == "index.json":
        d = json.loads(zi.read(n))
        d["description"] += f"；补 {len(new)} 条重定向目标写法（如 OALD 的 look-forward-to），让查到的短语词条也挂上词频"
        zo.writestr(n, json.dumps(d, ensure_ascii=False, indent=1))
    elif not n.startswith("term_meta_bank"):
        zo.writestr(n, zi.read(n))
for n, rows in banks.items():
    zo.writestr(n, json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
zo.close(); zi.close()
total = sum(len(r) for r in banks.values())
print("total", total)
