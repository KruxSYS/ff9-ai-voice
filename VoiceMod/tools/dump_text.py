"""Dump FF9 PC English text assets (.mes) from resources.assets.

Usage: python3 -I dump_text.py <FF9_Data dir> <out dir> [lang=us]
Unity 5 keeps the Resources path table in mainData's ResourceManager.
"""
import os, sys, collections
import UnityPy

data_dir, out_dir = sys.argv[1], sys.argv[2]
lang = sys.argv[3] if len(sys.argv) > 3 else "us"
main = UnityPy.load(os.path.join(data_dir, "mainData"))
rm = next(o for o in main.objects if o.type.name == "ResourceManager").read_typetree()
paths = collections.defaultdict(list)
for p, ptr in rm["m_Container"]:
    paths[ptr["m_PathID"]].append(p)

res = UnityPy.load(os.path.join(data_dir, "resources.assets"))
marker = f"/text/{lang}/"
n = 0
for obj in res.objects:
    if obj.type.name != "TextAsset":
        continue
    for p in paths.get(obj.path_id, []):
        if marker not in p:
            continue
        s = obj.read().m_Script
        raw = s.encode("utf-8", "surrogateescape") if isinstance(s, str) else bytes(s)
        dst = os.path.join(out_dir, p.split(marker, 1)[1])
        if not os.path.splitext(dst)[1]:
            dst += ".txt"
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(raw)
        n += 1
print("dumped", n, "files")
