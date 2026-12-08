"""Add curly-apostrophe twins to frequency dict keys (in place). Usage: python apos_twins.py <zip>..."""
import json, sys, zipfile, os, re
sys.stdout.reconfigure(encoding="utf-8")
for p in sys.argv[1:]:
    zf = zipfile.ZipFile(p); names = zf.namelist()
    idx = json.loads(zf.read("index.json").decode("utf-8-sig"))
    rows = []
    for n in sorted(names, key=lambda x: (len(x), x)):
        if n.startswith("term_meta_bank"): rows += json.loads(zf.read(n).decode("utf-8-sig"))
    zf.close()
    have = {r[0] for r in rows}
    add = [[r[0].replace("'", "\u2019")] + r[1:] for r in rows if "'" in r[0] and r[0].replace("'", "\u2019") not in have]
    if not add or "弯撇号" in idx.get("description", ""):
        print(os.path.basename(p), "skip"); continue
    rows += add
    idx["description"] = idx.get("description", "") + f"；补 {len(add)} 条弯撇号（’）写法，供不做撇号归一化的 Yomitan 匹配"
    tmp = p + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        zo.writestr("index.json", json.dumps(idx, ensure_ascii=False, indent=1))
        for i in range(0, len(rows), 10000):
            zo.writestr(f"term_meta_bank_{i // 10000 + 1}.json", json.dumps(rows[i:i + 10000], ensure_ascii=False))
    os.replace(tmp, p)
    print(os.path.basename(p), "added", len(add))
