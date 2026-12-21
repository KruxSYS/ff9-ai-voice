"""Attribute battle text lines to the enemy that says them.

Usage: python3 -I battle_speakers.py <p0data2.bin> <p0data7.bin> <memoria src> <hades-workshop/Source> <text_raw> <out dir>

Battle .mes layout: [enemy type names (TypCount)][attack names (AtkCount)][extra script texts].
Boss taunts are attack names ("No more games.") shown when the enemy uses that attack, so the
speaker is the enemy type whose AI entry issues Attack/AttackSpecial (0x38/0xE5) with that id.
BattleDialog (0xD0) texts are attributed to the entry that shows them.
Battle script entry 1+k drives enemy type k (entry 0 is the scene's main script).
Writes battle_speakers.csv: battle, msg, speaker, how.
"""
import csv, os, re, sys, collections
import UnityPy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I does not add the script dir
import eb_speakers as E

TAG = re.compile(r"\[[^\]]*\]")


def load_assets(bundle, pattern):
    out = {}
    for path, obj in UnityPy.load(bundle).container.items():
        m = re.search(pattern, path)
        if m:
            raw = obj.read().m_Script
            out[m.group(1)] = raw.encode("utf-8", "surrogateescape") if isinstance(raw, str) else bytes(raw)
    return out


def main(p2, p7, memsrc, hwsrc, text_raw, out):
    ops, varops, _ = E.load_hw(hwsrc)
    dec = E.Decoder(ops, varops)
    src = open(os.path.join(memsrc, "Assembly-CSharp/Global/ff9/Battle/FF9BattleDB.SceneData.cs"), encoding="utf-8").read()
    scene = {a.lower(): int(b) for a, b in re.findall(r'"BSC_([^"]+)",\s*(\d+)', src)}
    heads = load_assets(p2, r"/battlescene/evt_battle_([^/]+)/dbfile0000\.raw16\.bytes$")
    scripts = load_assets(p7, r"/eventbinary/battle/us/evt_battle_([^/]+)\.eb\.bytes$")
    rows, stats = [], collections.Counter()
    for name, bid in sorted(scene.items(), key=lambda kv: kv[1]):
        if name not in heads or name not in scripts:
            stats["missing"] += 1; continue
        typ, atk = heads[name][2], heads[name][3]
        mes_path = os.path.join(text_raw, "battle", f"{bid}.mes")
        if not os.path.exists(mes_path):
            stats["no_text"] += 1; continue
        texts = open(mes_path, encoding="utf-8", errors="replace").read().split("[ENDN]")
        names = [TAG.sub("", t).strip() for t in texts[:typ]]
        users = collections.defaultdict(set)
        dialog = collections.defaultdict(set)
        b = scripts[name]
        for ei, ranges in enumerate(E.parse_eb(b)):
            if not ranges:
                continue
            who = names[ei - 1] if 1 <= ei <= typ else "(scene script)"
            for _, s, e in ranges:
                for op, args in dec.ops_in(b, s, e):
                    if op in (0x38, 0xE5) and args and args[0] is not None:
                        users[typ + args[0]].add(who)
                    elif op == 0xD0 and args and args[0] is not None:
                        dialog[args[0]].add(who)
        for msg in sorted(set(users) | set(dialog)):
            if msg >= len(texts):
                continue
            who = dialog.get(msg) or users.get(msg)
            rows.append(dict(battle=bid, msg=msg, speaker=" / ".join(sorted(who)),
                             how="dialog" if msg in dialog else "attack", text=TAG.sub("", texts[msg]).strip()))
        stats["scenes"] += 1
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "battle_speakers.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(dict(stats), "rows", len(rows))


if __name__ == "__main__":
    main(*sys.argv[1:7])
