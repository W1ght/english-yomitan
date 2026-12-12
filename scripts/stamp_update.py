"""Add Yomitan update metadata to built dictionary zips.

Usage: python stamp_update.py <owner/repo> <out-repo-dir> <zip>...

For every zip: set isUpdatable / indexUrl / downloadUrl in index.json (pointing at
this repo's `indexes/<name>.json` on main and the latest GitHub release), append a
`+uYYYYMMDD` suffix to the revision so existing installs see an update, rewrite the
zip in place, and write the same index.json to <out-repo-dir>/indexes/<name>.json.
"""
import json
import os
import re
import sys
import zipfile
from datetime import date

repo, out_dir, zips = sys.argv[1], sys.argv[2], sys.argv[3:]
stamp = "+u" + date.today().strftime("%Y%m%d")
os.makedirs(os.path.join(out_dir, "indexes"), exist_ok=True)
for z in zips:
    name = os.path.basename(z)
    stem = name[:-4]
    with zipfile.ZipFile(z) as zi:
        members = [(i, zi.read(i.filename)) for i in zi.infolist()]
    idx = json.loads(next(b for i, b in members if i.filename == "index.json"))
    idx["revision"] = re.sub(r"\+u\d{8}$", "", str(idx.get("revision", ""))) + stamp
    idx["isUpdatable"] = True
    idx["indexUrl"] = f"https://raw.githubusercontent.com/{repo}/main/indexes/{stem}.json"
    idx["downloadUrl"] = f"https://github.com/{repo}/releases/latest/download/{name}"
    text = json.dumps(idx, ensure_ascii=False, indent=2)
    tmp = z + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for i, b in members:
            zo.writestr(i.filename, text.encode("utf-8") if i.filename == "index.json" else b,
                        compress_type=zipfile.ZIP_DEFLATED)
    os.replace(tmp, z)
    with open(os.path.join(out_dir, "indexes", stem + ".json"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(name, idx["title"], idx["revision"])
