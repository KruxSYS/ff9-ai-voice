"""Build the FF9 voice script (every spoken line, with speaker) from dumped .mes text.

Usage: python3 -I build_script.py <text_raw dir> <out dir>
  text_raw: output of dump_text.py (field/*.mes, battle/*.mes)
Writes:
  lines.csv      one row per voiceable page: kind, zone, msg, page, speaker, text, voice_path
  characters.csv speaker, lines, words, zones (sorted by words)

Message numbering follows Memoria (FF9TextTool.ExtractSentense / EmbadedSentenseLoader):
the Nth "[STRT=" entry of a file is message N. Page suffix _P<n> follows VoicePlayer.cs.
"""
import csv, os, re, sys, collections

PARTY_TAGS = {
    "ZDNE": "Zidane", "VIVI": "Vivi", "DGGR": "Dagger", "STNR": "Steiner",
    "FRYA": "Freya", "QUIN": "Quina", "EIKO": "Eiko", "AMRT": "Amarant",
}
OPEN_QUOTES = "“\""
# Tags whose value changes at run time: renameable party names, numbers, items, party slots, table texts.
VAR_TAGS = list(PARTY_TAGS) + ["NUMB", "ITEM", "PTY1", "PTY2", "PTY3", "PTY4", "TEXT"]
VAR_RE = re.compile(r"\[(" + "|".join(VAR_TAGS) + r")(=[^\]]*)?\]")
TAG = re.compile(r"\[[^\]]*\]")


def clean(s):
    for tag, name in PARTY_TAGS.items():
        s = s.replace(f"[{tag}]", name)
    s = s.replace("[PNEW]", "")
    s = TAG.sub("", s)
    s = s.replace("\n ", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", s).strip()


def split_field(text):
    """Memoria's ExtractSentense: optional [TXID=n] blocks, then one id per [STRT=."""
    out = {}
    blocks = text.split("[TXID=")
    starts_with_id = text.startswith("[TXID=")
    for i, b in enumerate(blocks):
        mid = 0
        if i > 0 or starts_with_id:
            end = b.index("]")
            mid = int(b[:end] or 0)
            b = b[end + 1:]
            if not b:
                continue
        seq = b.split("[STRT=")
        for part in seq[1:]:
            out[mid] = "[STRT=" + part
            mid += 1
    return out


def page_vars(raw, has_header):
    """Variable tags in the spoken part of a page (the speaker header line is not spoken)."""
    if "[CHOO]" in raw:
        raw = raw.split("[CHOO]", 1)[0]
    if has_header:
        kept = TAG.sub(lambda m: m.group(0) if m.group(0)[1:5] in VAR_TAGS else "", raw)   # keep [ITEM=0] etc.
        parts = [l for l in kept.split("\n") if l.strip()]
        raw = "\n".join(parts[1:])
    found = []
    for m in VAR_RE.finditer(raw):
        if m.group(1) == "TEXT" and m.group(2) in ("=0,0", None):
            continue  # [TEXT=0,0] is window layout, not a variable
        if m.group(1) not in found:
            found.append(m.group(1))
    return ",".join(found)


def parse_page(raw):
    """Return (speaker, body, kind) for one dialogue page."""
    body = raw
    if "[CHOO]" in body:
        prompt, options = body.split("[CHOO]", 1)
        speaker, text, _ = parse_page(prompt)
        opts = " / ".join(o for o in (clean(x) for x in options.split("\n")) if o)
        return speaker, f"{text} [options: {opts}]", "choice"
    lines = TAG.sub(lambda m: m.group(0) if m.group(0)[1:5] in PARTY_TAGS else "", body).split("\n")
    lines = [l for l in lines if l.strip()]
    second = lines[1].lstrip()[:1] if len(lines) >= 2 else ""
    header = clean(lines[0]) if lines else ""
    looks_like_name = (header and header[:1] not in OPEN_QUOTES + "(" and not re.search(r"[.!?…,]$", header)
                       and len(header.split()) <= 4)
    if second and (second in OPEN_QUOTES or (second == "(" and looks_like_name)):   # name header, then speech or a thought
        speaker = clean(lines[0])
        body_text = clean("\n".join(lines[1:]))
        return speaker, body_text, "thought" if body_text.startswith("(") else "dialogue"
    text = clean(body)
    if not text:
        return None, "", "empty"
    if text[:1] in OPEN_QUOTES:
        return "(unnamed)", text, "dialogue"
    if text.startswith("(") and text.endswith(")"):
        return "(unnamed)", text, "thought"
    return None, text, "narration"


def main(src, dst):
    os.makedirs(dst, exist_ok=True)
    rows = []
    fdir = os.path.join(src, "field")
    for fn in sorted(os.listdir(fdir), key=lambda f: (len(f), f)):
        if not fn.endswith(".mes") or not fn[:-4].isdigit():
            continue  # e.g. 71m.mes: mobile-only variant of zone 71, never loaded on PC
        zone = fn[:-4]
        text = open(os.path.join(fdir, fn), encoding="utf-8", errors="replace").read()
        for mid, entry in sorted(split_field(text).items()):
            entry = entry.split("[ENDN]")[0]
            if "[TBLE=" in entry:
                continue
            entry = re.sub(r"^\[STRT=[^\]]*\]", "", entry)
            pages = entry.split("[PAGE]")
            for pi, page in enumerate(pages):
                speaker, body, kind = parse_page(page)
                if kind == "empty":
                    continue
                suffix = f"_P{pi}" if len(pages) > 1 else ""
                header = bool(speaker) and speaker != "(unnamed)"
                rows.append(dict(kind=kind, zone=zone, msg=mid, page=pi if len(pages) > 1 else "",
                                 speaker=speaker or "", text=body,
                                 voice_path=f"Voices/us/{zone}/va_{mid}{suffix}",
                                 vars=page_vars(page, header)))
    bdir = os.path.join(src, "battle")
    for fn in sorted(os.listdir(bdir), key=lambda f: (len(f), f)):
        if not fn.endswith(".mes"):
            continue
        btl = fn[:-4]
        text = open(os.path.join(bdir, fn), encoding="utf-8", errors="replace").read()
        entries = text.split("[ENDN]")
        if text.endswith("[ENDN]"):
            entries = entries[:-1]
        names = [clean(e) for e in entries]
        enemy = names[0] if names else ""
        for i, e in enumerate(names):
            # Spoken battle lines are full sentences; ability/enemy names are short labels.
            if not re.search(r"[.!?…”]$", e):
                continue
            if len(e.split()) < 3 and not re.search(r"[!?…]$|\.\.\.$", e):
                continue  # short labels ("Attack.") are names; short shouts ("MOMMY!", "Who you?") are speech
            if e in ("Annihilated...", "Back attack!", "Preemptive strike!") or e.startswith("Gained more"):
                continue
            rows.append(dict(kind="battle", zone=btl, msg=i, page="", speaker=f"{enemy} (battle?)",
                             text=e, voice_path=f"Voices/us/battle/{btl}/va_{i}",
                             vars=page_vars(entries[i], False)))

    with open(os.path.join(dst, "lines.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    stats = collections.defaultdict(lambda: [0, 0, set()])
    for r in rows:
        if r["kind"] in ("dialogue", "thought", "battle"):
            s = stats[r["speaker"]]
            s[0] += 1
            s[1] += len(r["text"].split())
            s[2].add(r["zone"] if r["kind"] != "battle" else "b" + r["zone"])
    with open(os.path.join(dst, "characters.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["speaker", "lines", "words", "zones"])
        for sp, (n, words, zones) in sorted(stats.items(), key=lambda kv: -kv[1][1]):
            w.writerow([sp, n, words, " ".join(sorted(zones, key=lambda z: (len(z), z)))])
    kinds = collections.Counter(r["kind"] for r in rows)
    print("rows", len(rows), dict(kinds), "speakers", len(stats))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
