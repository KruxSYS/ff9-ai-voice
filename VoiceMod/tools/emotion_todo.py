"""List voiced lines scene by scene for delivery tagging, and expand finished tags.

Usage:
  python3 -I emotion_todo.py list   <analysis dir>   -> script/direction/emotion_todo.tsv (E-ids, story order)
  python3 -I emotion_todo.py expand <analysis dir>   -> script/direction/emotion.csv (voice_path, emotion, emo_alpha)

Tags are written to script/direction/emotion_codes.tsv as "E-id<TAB>code", code = one or more
<letter><1-3>: h happy, a angry, s sad, f afraid, d disgusted, m melancholic, u surprised, c calm.
Lines never tagged (menu/card boilerplate, neutral one-liners) get DEFAULT_CODE on expand.
Other codes: "-" not speech, "=Speaker [code]" fix the speaker, ":text" replace the spoken text.
"""
import csv, json, os, re, sys, collections

EMO = {"h": "happy", "a": "angry", "s": "sad", "f": "afraid", "d": "disgusted", "m": "melancholic",
       "u": "surprised", "c": "calm"}
LEVEL = {1: 0.35, 2: 0.6, 3: 0.85}
ALPHA = {1: 0.55, 2: 0.7, 3: 0.8}   # overall strength; capped so emotion never washes out the voice
DEFAULT_CODE = "c1"                  # lines without a reviewed tag: plain, light calm delivery


def parse_code(code):
    parts = re.findall(r"([hasfdmuc])([123])", code)
    if not parts or "".join(a + b for a, b in parts) != code.strip():
        raise ValueError(f"bad code {code!r}")
    vec = {EMO[a]: LEVEL[int(b)] for a, b in parts}
    return vec, ALPHA[max(int(b) for _, b in parts)]


def story_order(a):
    """Zone -> smallest field map number using it (map ids are roughly chronological)."""
    first = {}
    for r in csv.DictReader(open(f"{a}/script/speakers.csv", encoding="utf-8")):
        z, m = r["zone"], int(r["map"])
        first[z] = min(first.get(z, 10**9), m)
    return first


def list_todo(a):
    rows = [r for r in csv.DictReader(open(f"{a}/script/voice_lines.csv", encoding="utf-8"))
            if r["voice"] in ("yes", "letter")]
    order = story_order(a)
    def key(r):
        if r["kind"] == "battle":
            return (1, int(r["zone"]), int(r["msg"]), r["page"])
        return (0, order.get(r["zone"], 10**9), int(r["zone"]), int(r["msg"]), r["page"])
    rows.sort(key=key)
    seen = {}
    out = []
    for r in rows:
        k = (r["character"], r["spoken"])
        if k in seen:
            seen[k]["paths"].append(r["voice_path"])
            continue
        e = dict(id=f"E{len(out):05d}", scene=("b" if r["kind"] == "battle" else "z") + r["zone"],
                 character=r["character"], spoken=r["spoken"], kind=r["kind"], paths=[r["voice_path"]])
        seen[k] = e
        out.append(e)
    with open(f"{a}/script/direction/emotion_todo.tsv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "scene", "character", "kind", "spoken", "voice_paths"])
        for e in out:
            w.writerow([e["id"], e["scene"], e["character"], e["kind"], e["spoken"], " ".join(e["paths"])])
    print(len(out), "lines to tag in", len({e['scene'] for e in out}), "scenes")


BOILERPLATE = re.compile(
    r"\b(cards?|card game)\b.*\b(play|game|5|five|enough|need|minimum|want|wanna|challenge)\b|"
    r"\b(play|game|5|five|enough|need|minimum|wanna)\b.*\bcards?\b|"
    r"^(Save|Let’s save|Rest inside a tent|You don’t have any tents|What do you want to do|Throw away a letter|"
    r"Which letter do you want|I want you to deliver|I have a favor to ask|I’ll give you this in exchange|"
    r"Can I help you, kupo|Thanks for helping out with the mail)", re.I)


def next_batch(a, n=400):
    """Print the next n lines to review: after the last reviewed id, skipping texts already reviewed
    and card-game/menu boilerplate (those keep the reference tone or inherit the tag of the same text)."""
    todo = list(csv.DictReader(open(f"{a}/script/direction/emotion_todo.tsv", encoding="utf-8"), delimiter="\t"))
    path = f"{a}/script/direction/emotion_codes.tsv"
    last = -1
    for line in open(path, encoding="utf-8"):
        m = re.match(r"#\s*reviewed-through\s+E(\d+)", line)
        if m:
            last = max(last, int(m.group(1)))
    seen = {r["spoken"] for r in todo[:last + 1]}
    shown = 0
    for r in todo[last + 1:]:
        if shown >= n:
            break
        if r["spoken"] in seen or BOILERPLATE.search(r["spoken"]):
            seen.add(r["spoken"])
            continue
        seen.add(r["spoken"])
        print(r["id"][1:], r["character"][:13] + ":", r["spoken"][:120])
        shown += 1
    rest = sum(1 for r in todo[last + 1:])
    print(f"# shown {shown}; next reviewed-through marker = last id above; {rest} ids after the marker")


def expand(a):
    todo = {r["id"]: r for r in csv.DictReader(open(f"{a}/script/direction/emotion_todo.tsv", encoding="utf-8"),
                                               delimiter="\t")}
    codes, overrides, spoken_fix = {}, {}, {}
    with open(f"{a}/script/direction/emotion_codes.tsv", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            eid, rest = line.split(None, 1)
            rest = rest.strip()
            if rest == "-":                       # not speech after all
                overrides[eid] = "-"; continue
            if rest.startswith(":"):              # ":new spoken text" (a variable the scan missed, etc.)
                spoken_fix[eid] = rest[1:].strip(); continue
            if rest.startswith("="):              # "=Speaker Name [code]": wrong speaker found while reading
                m = re.match(r"=(.+?)(?:\s+((?:[hasfdmuc][123])+))?$", rest)
                overrides[eid] = m.group(1).strip()
                if m.group(2):
                    codes[eid] = m.group(2)
                continue
            codes[eid] = rest
    by_text = {}
    for eid, code in codes.items():
        if eid in todo:
            by_text.setdefault(todo[eid]["spoken"], code)
    inherited = 0
    for eid, r in todo.items():   # same words, same delivery (e.g. each moogle's copy of a menu line)
        if eid not in codes and eid not in overrides and r["spoken"] in by_text:
            codes[eid] = by_text[r["spoken"]]; inherited += 1
    defaulted = 0
    for eid in todo:              # never reviewed individually (menu/card boilerplate, neutral one-liners)
        if eid not in codes and eid not in overrides:
            codes[eid] = DEFAULT_CODE; defaulted += 1
    rows, bad = [], []
    for eid, code in codes.items():
        if eid not in todo:
            bad.append(eid); continue
        vec, alpha = parse_code(code)
        for p in todo[eid]["voice_paths"].split():
            rows.append((p, json.dumps(vec), alpha))
    with open(f"{a}/script/direction/speaker_overrides.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["voice_path", "speaker"])
        for eid, sp in overrides.items():
            for p in todo[eid]["voice_paths"].split():
                w.writerow([p, sp])
    with open(f"{a}/script/direction/reword_extra.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["voice_path", "marked", "spoken"])
        for eid, sp in spoken_fix.items():
            for p in todo[eid]["voice_paths"].split():
                w.writerow([p, todo[eid]["spoken"], sp])
    with open(f"{a}/script/direction/emotion.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["voice_path", "emotion", "emo_alpha"])
        w.writerows(rows)
    c = collections.Counter(re.sub(r"[123]", "", c) for c in codes.values())
    print(f"{len(codes)} tagged lines ({inherited} inherited by identical text, {defaulted} default "
          f"{DEFAULT_CODE}) -> {len(rows)} voice files; "
          f"{len(overrides)} speaker fixes; unknown ids: {bad[:5]}")
    print("by emotion:", c.most_common(12))


if __name__ == "__main__":
    if sys.argv[1] == "next":
        next_batch(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 400)
    else:
        {"list": list_todo, "expand": expand}[sys.argv[1]](sys.argv[2])
