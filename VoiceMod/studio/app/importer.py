"""Import voice_lines.csv (from VoiceMod/tools/merge_speakers.py) into the studio database.

Re-importing is safe: recordings keep their id (hash of character + text), status, takes and notes,
and lines edited in the web UI keep the edited text and emotion.
Recordings that disappear from the script are marked inactive, never deleted.
"""
import collections
import csv
import hashlib
import os
import re
import time

from . import db

SCRIPT_DIR = os.environ.get("STUDIO_SCRIPT", "/data/script")
PARTY = ["Zidane", "Garnet", "Vivi", "Steiner", "Freya", "Quina", "Eiko", "Amarant"]
VOICED = {"yes", "letter"}


def line_id(character, text):
    return hashlib.sha1(f"{character}\0{text}".encode("utf-8")).hexdigest()[:12]


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "x"
    return f"{s}-{hashlib.sha1(name.encode('utf-8')).hexdigest()[:4]}"


def spoken(row):
    if row.get("spoken"):
        return row["spoken"].strip()   # set by merge_speakers.py (rewording, embedded speaker names)
    text = row["text"]
    if row["kind"] == "choice":
        text = re.sub(r"\s*\[options:.*\]$", "", text)
    if row["voice"] == "letter":
        text = re.sub(r"^From to\s*", "", text)
    return text.strip()


def tier_of(name, unique_lines):
    if name in PARTY:
        return "party"
    if unique_lines >= 20:
        return "major"
    if unique_lines >= 5:
        return "supporting"
    return "bit"


def load_overrides():
    """Optional spoken_overrides.csv: line_id, spoken_text, emotion (JSON), emo_alpha."""
    path = os.path.join(SCRIPT_DIR, "spoken_overrides.csv")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {r["line_id"]: r for r in csv.DictReader(f)}


def run():
    path = os.path.join(SCRIPT_DIR, "voice_lines.csv")
    if not os.path.exists(path):
        return {"error": f"{path} not found"}
    with open(path, encoding="utf-8") as f:
        # Zones like "71m" are mobile-only text variants the PC game never loads.
        rows = [r for r in csv.DictReader(f) if r["voice"] in VOICED and r["character"] and r["zone"].isdigit()]
    overrides = load_overrides()

    recs = {}
    targets = []
    for r in rows:
        text = r["text"]
        lid = line_id(r["character"], text)
        rec = recs.get(lid)
        order = int(r["zone"]) * 10000 + int(r["msg"]) if r["kind"] != "battle" else 100_000_000 + int(r["zone"]) * 1000 + int(r["msg"])
        if rec is None:
            rec = recs[lid] = dict(id=lid, character=r["character"], text=text, spoken_text=spoken(r),
                                   kind="letter" if r["voice"] == "letter" else r["kind"], source=r["source"],
                                   speakers=collections.Counter(), order_key=order, occurrences=0,
                                   words=len(spoken(r).split()), emotion=r.get("emotion") or None,
                                   emo_alpha=r.get("emo_alpha") or None)
        rec["occurrences"] += 1
        rec["speakers"][r["speaker"]] += 1
        rec["order_key"] = min(rec["order_key"], order)
        targets.append((r["voice_path"], lid, r["zone"], int(r["msg"]), r["page"], r["kind"]))

    per_char = collections.defaultdict(lambda: dict(lines=0, names=collections.Counter(), field=0))
    for rec in recs.values():
        c = per_char[rec["character"]]
        c["lines"] += 1
        c["names"].update(rec["speakers"])
        c["field"] += rec["kind"] != "battle"

    con = db.connect()
    now = time.time()
    with con:
        con.execute("UPDATE lines SET active=0")
        con.execute("UPDATE characters SET active=0")
        for name, c in per_char.items():
            shown = "; ".join(n for n, _ in c["names"].most_common(5))
            con.execute(
                """INSERT INTO characters(slug, name, tier, shown_as, battle_only, active) VALUES (?,?,?,?,?,1)
                   ON CONFLICT(name) DO UPDATE SET tier=excluded.tier, shown_as=excluded.shown_as,
                   battle_only=excluded.battle_only, active=1""",
                (slugify(name), name, tier_of(name, c["lines"]), shown, int(c["field"] == 0)))
        for rec in recs.values():
            ov = overrides.get(rec["id"], {})
            sp = ov.get("spoken_text") or rec["spoken_text"]
            emotion = ov.get("emotion") or rec.get("emotion") or None
            emo_alpha = ov.get("emo_alpha") or rec.get("emo_alpha") or None
            con.execute(
                """INSERT INTO lines(id, character, text, spoken_text, kind, source, speakers, order_key, occurrences,
                                     words, emotion, emo_alpha, script_text, script_emotion, script_alpha, active, updated)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)
                   ON CONFLICT(id) DO UPDATE SET
                   spoken_text=CASE WHEN lines.edited=1 THEN lines.spoken_text ELSE excluded.spoken_text END, kind=excluded.kind,
                   source=excluded.source, speakers=excluded.speakers, order_key=excluded.order_key,
                   occurrences=excluded.occurrences, words=excluded.words,
                   emotion=CASE WHEN lines.edited=1 THEN lines.emotion ELSE COALESCE(excluded.emotion, lines.emotion) END,
                   emo_alpha=CASE WHEN lines.edited=1 THEN lines.emo_alpha
                                  ELSE COALESCE(excluded.emo_alpha, lines.emo_alpha) END,
                   script_text=excluded.script_text, script_emotion=COALESCE(excluded.script_emotion, lines.script_emotion),
                   script_alpha=COALESCE(excluded.script_alpha, lines.script_alpha),
                   active=1""",
                (rec["id"], rec["character"], rec["text"], sp, rec["kind"], rec["source"],
                 "; ".join(n for n, _ in rec["speakers"].most_common()), rec["order_key"], rec["occurrences"],
                 len(sp.split()), emotion, float(emo_alpha) if emo_alpha else None,
                 sp, emotion, float(emo_alpha) if emo_alpha else None, now))
        con.execute("DELETE FROM targets")
        con.executemany("INSERT OR REPLACE INTO targets VALUES (?,?,?,?,?,?)", targets)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('imported', ?)", (str(now),))
    stats = dict(recordings=len(recs), targets=len(targets), characters=len(per_char))
    con.close()
    return stats
