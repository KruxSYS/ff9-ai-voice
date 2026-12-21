"""Collect per-character context for writing voice descriptions.

Usage: python3 -I casting_context.py <script dir> <studio characters.json> <out.jsonl>
For each character without a voice: models used (gender/age/race hints), regions, line samples.
"""
import csv, json, re, sys, collections

REGION = {"lind": "Lindblum", "alex": "Alexandria", "treno": "Treno", "dali": "Dali", "cleyra": "Cleyra",
          "sari": "Madain Sari", "mage": "Black Mage Village", "gate": "North/South Gate", "suna": "Desert Palace",
          "eva": "Iifa Tree", "choco": "Chocobo's Forest", "pata": "Conde Petie", "last": "Memoria/Crystal World",
          "kuina": "Qu's Marsh", "pandemo": "Pandemonium", "bal": "Bran Bal", "downship": "Alexandria (downtown/ship)",
          "burmecia": "Burmecia", "pina": "Pinnacle Rocks", "fossil": "Fossil Roo", "oeil": "Oeil Vert",
          "ipsen": "Ipsen's Castle", "ice": "Ice Cavern", "gulugu": "Gulug Volcano", "dag": "Daguerreo",
          "eforest": "Evil Forest", "giz": "Gizamaluke's Grotto", "cargo": "Cargo Ship", "hilda": "Hilda Garde",
          "est": "Esto Gaza", "gargan": "Gargan Roo", "ending": "Ending", "kuwan": "Quan's Dwelling",
          "shrine": "Shrine", "rose": "Red Rose", "inv": "Invincible", "tera": "Terra", "tot": "Tot's Tower",
          "mognet": "Mognet"}


def main(sdir, chars_json, out):
    chars = {c["name"]: c for c in json.load(open(chars_json, encoding="utf-8"))}
    refs = collections.defaultdict(list)
    for r in csv.DictReader(open(f"{sdir}/speakers.csv", encoding="utf-8")):
        refs[(r["zone"], r["msg"])].append(r)
    info = collections.defaultdict(lambda: dict(models=collections.Counter(), regions=collections.Counter(),
                                                lines=[], kinds=collections.Counter(), shown=collections.Counter()))
    for r in csv.DictReader(open(f"{sdir}/voice_lines.csv", encoding="utf-8")):
        if r["voice"] not in ("yes", "letter") or not r["character"] or not r["zone"].isdigit():
            continue
        i = info[r["character"]]
        i["kinds"][r["kind"]] += 1
        i["shown"][r["speaker"]] += 1
        if r["text"] not in i["lines"]:
            i["lines"].append(r["text"])
        for ref in refs.get((r["zone"], r["msg"]), []):
            if ref["model_desc"]:
                i["models"][ref["model_desc"]] += 1
            m = re.match(r"evt_([a-z]+)", ref["script"])
            if m:
                i["regions"][REGION.get(m.group(1), m.group(1))] += 1
    with open(out, "w", encoding="utf-8") as f:
        for name, c in sorted(chars.items(), key=lambda kv: (-kv[1]["lines"])):
            if c["voice_name"]:
                continue
            i = info[name]
            lines = i["lines"]
            calm = [l for l in lines if "!" not in l and len(l.split()) >= 5]
            f.write(json.dumps(dict(
                name=name, slug=c["slug"], tier=c["tier"], lines=c["lines"], battle_only=c["battle_only"],
                shown_as=[n for n, _ in i["shown"].most_common(4)],
                models=[m for m, _ in i["models"].most_common(3)],
                regions=[g for g, _ in i["regions"].most_common(3)],
                samples=[l[:160] for l in (lines[:3] + calm[:3])][:5],
                calm=calm[:12],
            ), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
