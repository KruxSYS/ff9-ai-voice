"""List voiced lines whose spoken text contains run-time variables, with visible markers.

Usage: python3 -I reword_todo.py <analysis dir>
Writes <analysis>/script/direction/reword_todo.tsv: id, character, kind, marked text, voice_paths.
Markers: {Zidane} {Dagger} ... for renameable party names, {NUMBER}, {ITEM}, {TEXT} (names from a table),
{PARTY1..4}. The rewording itself is written to direction/reword.csv (voice_path, spoken).
"""
import csv, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_script as b

MARK = {**{k: "{" + v + "}" for k, v in b.PARTY_TAGS.items()}, "NUMB": "{NUMBER}", "ITEM": "{ITEM}",
        "PTY1": "{PARTY1}", "PTY2": "{PARTY2}", "PTY3": "{PARTY3}", "PTY4": "{PARTY4}"}


def marked_clean(raw):
    def sub(m):
        tag, arg = m.group(1), m.group(2)
        if tag == "TEXT" and arg not in ("=0,0", None):
            return "{TEXT}"
        return MARK.get(tag, m.group(0))
    raw = b.VAR_RE.sub(sub, raw)
    raw = raw.replace("[PNEW]", "")
    raw = b.TAG.sub("", raw)
    return re.sub(r"\s+", " ", raw.replace("\n ", " ").replace("\n", " ")).strip()


def main(a):
    rows = [r for r in csv.DictReader(open(f"{a}/script/voice_lines.csv", encoding="utf-8"))
            if r["voice"] in ("yes", "letter") and r["vars"]]
    done = set()
    for fn in ("reword.csv", "reword_extra.csv"):   # already reworded (by voice path): skip
        path = f"{a}/script/direction/{fn}"
        if os.path.exists(path):
            done |= {r["voice_path"] for r in csv.DictReader(open(path, encoding="utf-8"))}
    rows = [r for r in rows if r["voice_path"] not in done]
    cache = {}

    def raw_of(r):
        key = ("battle" if r["kind"] == "battle" else "field", r["zone"])
        if key not in cache:
            text = open(f"{a}/text_raw/{key[0]}/{r['zone']}.mes", encoding="utf-8", errors="replace").read()
            if key[0] == "battle":
                cache[key] = dict(enumerate(text.split("[ENDN]")))
            else:
                cache[key] = {k: v.split("[ENDN]")[0] for k, v in b.split_field(text).items()}
        entry = re.sub(r"^\[STRT=[^\]]*\]", "", cache[key].get(int(r["msg"]), ""))
        pages = entry.split("[PAGE]")
        page = pages[int(r["page"])] if r["page"] != "" and int(r["page"]) < len(pages) else pages[0]
        return page

    todo = {}
    for r in rows:
        page = raw_of(r)
        if "[CHOO]" in page:
            page = page.split("[CHOO]", 1)[0]
        lines = [l for l in page.split("\n") if l.strip()]
        # drop the speaker header line (it is shown, not spoken)
        if r["source"] == "text" and len(lines) > 1 and b.clean(lines[0]) == r["speaker"]:
            page = "\n".join(lines[1:])
        text = marked_clean(page)
        m = re.match(r"^((?:[A-Z][\w’'-]*)(?: [A-Z][\w’'-]*){0,2}|\{\w+\}) “(.+)”$", text)
        if r["kind"] == "battle" and m:
            text = m.group(2)
        if r["voice"] == "letter":   # drop the "From X to Y" header line before cleaning
            text = marked_clean(page.split("\n", 1)[1] if "\n" in page else page)
        if "{" not in text:
            continue   # the variable was only in the (unspoken) header
        key = (r["character"], text)
        todo.setdefault(key, dict(kind=r["kind"], paths=[]))["paths"].append(r["voice_path"])
    os.makedirs(f"{a}/script/direction", exist_ok=True)
    out_name = sys.argv[2] if len(sys.argv) > 2 else "reword_todo.tsv"
    with open(f"{a}/script/direction/{out_name}", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "character", "kind", "marked", "voice_paths"])
        for i, ((ch, text), v) in enumerate(todo.items()):
            w.writerow([f"S{i:04d}" if out_name != "reword_todo.tsv" else f"R{i:04d}", ch, v["kind"], text,
                        " ".join(v["paths"])])
    print(len(todo), "lines to reword")


if __name__ == "__main__":
    main(sys.argv[1])
