"""Merge printed speaker names (lines.csv) with event-script talkers (speakers.csv).

Usage: python3 -I merge_speakers.py <script dir>
Reads lines.csv + speakers.csv from <script dir>; writes voice_lines.csv and characters.csv.

Columns of voice_lines.csv:
  kind       dialogue | thought | choice | narration | battle
  zone, msg, page, voice_path   Memoria lookup key (VoicePlayer.cs)
  speaker    name as shown in the game (or resolved from the script)
  character  voice identity (variants merged, e.g. Dagger/Garnet, Cid's forms)
  source     text | script-entry | script-model | battle-guess | none
  voice      yes | no | silent | letter   (whether this line needs audio)
"""
import csv, json, os, re, sys, collections

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "studio", "app"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_barks, emotion_todo  # noqa: E402
from speech import unabbreviate  # noqa: E402  (pronunciation fixes, shared with the studio)

# Voice identity for speakers shown under several names / models.
CHARACTER = {
    "Dagger": "Garnet", "Garnet": "Garnet", "Hooded Girl": "Garnet", "Princess Garnet": "Garnet",
    "Garnet HoodedA": "Garnet", "Garnet HoodedB": "Garnet", "Dagger Queen": "Garnet", "Garnet Child": "Garnet (child)",
    "Steiner Bis": "Steiner", "Steiner holding Dagger": "Steiner",
    "Zidane Pluto Knight": "Zidane", "Zidane holding Dagger": "Zidane", "(player character)": "Zidane",
    "Regent Cid": "Cid", "Regend Cid": "Cid", "Cid Oglop": "Cid", "Cid Frog": "Cid", "Cid Human": "Cid",
    "Kuja Trance": "Kuja", "Kuja Burned": "Kuja",
    "Queen Brahne": "Brahne", "Brahne": "Brahne",
    "Doctor Tot": "Tot", "Tot": "Tot",
    "Blank Pluto Knight": "Blank", "BlankB": "Blank",
    "MarcusA": "Marcus", "MarcusB": "Marcus", "Hooded Mystery Man": "Marcus", "CinnaB": "Cinna",
    "Mikoto": "Mikoto", "Black Waltz3 Broken": "Black Waltz No. 3",
    "FishC": "Eiko", "Moogle Male": "Moogle", "Moogle Female": "Moogle (female)",
    "Haagen": "Haagen, Pluto Knight VIII", "Weimar": "Weimar, Pluto Knight VII",
    "True": "Ragtime Mouse", "False": "Ragtime Mouse",   # quiz answer creatures in the Ragtime battles
}
SYSTEM_RE = re.compile(
    r"^(Received|Obtained|You have a letter|From to|Cannot carry|Error|debug|Test\b|Null\b|Skip FMV|"
    r"Party |Found |Nothing more|=|-|【|Got |Learned |.*(Gil|gil)\.?$)", re.I)
NON_SPEAKING_MODELS = re.compile(r"^(Chest|Barrel|Book|Pickaxe|Palace Weight|Ticket|Gulug Stone|Save The Queen|Unexisting|World )")


FIXES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "casting", "speaker_fixes.csv")
EMBEDDED = re.compile(r"^((?:[A-Z][\w’'-]*)(?: [A-Z][\w’'-]*){0,2}) “(.+)”$")   # Steiner “…”, Masked Man “…”
BATTLE_SYSTEM = re.compile(r"have no effect|^Absorbed |causes death|raised the attack|^Charging energy|"
                           r"^Reacting to the attack|^The fire (went|started)|^Enhanc|^Detecting |^Terminating |"
                           r"stone disables|^Failed to ")
MIRROR_ID = re.compile(r"^I(?:’m| am|’m the real)? ?(Zidane|Dagger|Vivi|Steiner|Quina|Eiko|Freya|Amarant)[.!]$|^I (Quina)!$")


def fix_battle(out, fixes_path=FIXES):
    """Correct battle speakers the scripts cannot tell us (see speaker_fixes.csv for one-off cases)."""
    battle = [r for r in out if r["kind"] == "battle"]
    dialog_texts = {r["text"] for r in battle if r["source"] == "battle-dialog"}
    spread = collections.defaultdict(set)
    for r in battle:
        spread[r["text"]].add(r["zone"])
    pos = {(r["zone"], int(r["msg"])): r for r in battle}
    handled = set()
    for r in battle:
        key = (r["zone"], int(r["msg"]))
        if BATTLE_SYSTEM.search(r["text"]):
            r["voice"], r["source"] = "no", "battle-system"
            handled.add(key); continue
        m = EMBEDDED.match(r["text"])
        if m:   # e.g. Steiner “Surrender at once!” : the line names its speaker (also in scripted dialog)
            r["speaker"], r["spoken"], r["source"] = m.group(1), m.group(2), "battle-fixed"
            handled.add(key); continue
        if r["source"] != "battle-guess":
            continue
        m = MIRROR_ID.match(r["text"])
        if m:   # mirror battles: “I’m Zidane!” then “Who are you?” from the same character
            name = m.group(1) or m.group(2)
            r["speaker"], r["source"] = name, "battle-fixed"
            nxt = pos.get((r["zone"], key[1] + 1))
            if nxt and nxt["text"].startswith("Who") and not MIRROR_ID.match(nxt["text"]):
                nxt["speaker"], nxt["source"] = name, "battle-fixed"
                handled.add((r["zone"], key[1] + 1))
            handled.add(key); continue
        if r["text"] in dialog_texts or len(spread[r["text"]]) >= 15:
            # Friendly-monster template text copied into many battle files; only scripts that
            # show it (BattleDialog) make it appear, and those rows are attributed exactly.
            r["voice"], r["source"] = "no", "battle-template"
            handled.add(key); continue
        if re.search(r"summon magic|an eidolon\?", r["text"]):
            r["speaker"], r["source"] = "Zidane", "battle-fixed"   # party reacting to a first summon
            handled.add(key); continue
        if r["text"] == "I think so.":
            r["speaker"], r["source"] = "Dagger", "battle-fixed"
            handled.add(key)
    if not os.path.exists(fixes_path):
        return
    rules = collections.defaultdict(list)
    for f in csv.DictReader(open(fixes_path, encoding="utf-8")):
        rules[(f["kind"], f["zone"])].append(f)
    for r in out:
        for f in rules.get((r["kind"], r["zone"]), []):
            if f["msg"] not in ("*", r["msg"]):
                continue
            if f["voice"] == "no":
                r["voice"], r["source"] = "no", "fixed"
            elif f["speaker"] and r["voice"] != "no":
                is_rule_handled = r["kind"] == "battle" and (r["zone"], int(r["msg"])) in handled
                if f["msg"] != "*" or not is_rule_handled:   # wildcards never override the rules above
                    r["speaker"] = f["speaker"]
                    r["source"] = "battle-fixed" if r["kind"] == "battle" else "fixed"
            break


# Overall emotion strength fixed per character (chosen by ear); everyone else keeps the strength of the line's tag.
CHARACTER_ALPHA = {"Zidane": 1.0, "Garnet": 1.0}


def apply_direction(out, d):
    """Spoken-text rewording and delivery tags written during script preparation (outside git)."""
    ddir = os.path.join(d, "direction")
    reword = {}
    for fn in ("reword.csv", "reword_extra.csv"):
        p = os.path.join(ddir, fn)
        if os.path.exists(p):
            for r in csv.DictReader(open(p, encoding="utf-8")):
                reword[r["voice_path"]] = r["spoken"]
    emotion = {}
    p = os.path.join(ddir, "emotion.csv")
    if os.path.exists(p):
        for r in csv.DictReader(open(p, encoding="utf-8")):
            emotion[r["voice_path"]] = (r["emotion"], r.get("emo_alpha", ""))
    p = os.path.join(ddir, "speaker_overrides.csv")
    if os.path.exists(p):   # found while reading scenes for delivery tags
        fix = {r["voice_path"]: r["speaker"] for r in csv.DictReader(open(p, encoding="utf-8"))}
        for r in out:
            sp = fix.get(r["voice_path"])
            if sp == "-":
                r["voice"], r["source"] = "no", "fixed"
            elif sp:
                r["speaker"], r["character"], r["source"] = sp, CHARACTER.get(sp, sp), "fixed"
    p = os.path.join(ddir, "letters.csv")
    if os.path.exists(p):   # Mognet letter senders, decided from the letter content
        senders = {r["voice_path"]: r["sender"] for r in csv.DictReader(open(p, encoding="utf-8"))}
        for r in out:
            if r["voice"] == "letter" and r["voice_path"] in senders:
                r["speaker"] = r["character"] = senders[r["voice_path"]]
                r["source"] = "letter-content"
    for r in out:
        if r["voice_path"] in reword and r["voice"] in ("yes", "letter"):
            sp = reword[r["voice_path"]].strip()
            if sp == "-":
                r["voice"] = "no"              # UI text, signs, inscriptions: nothing to say
            elif re.fullmatch(r"[.…!?()\s]*", sp):
                r["voice"] = "silent"          # a name-only line reduced to a pause
            r["spoken"] = sp
        if r["voice_path"] in emotion:
            r["emotion"], r["emo_alpha"] = emotion[r["voice_path"]]


def add_system_text(out, d):
    """Signs, prompts, notices and tutorials: who reads them and what is said (direction/system.csv, outside git)."""
    p = os.path.join(d, "direction", "system.csv")
    if not os.path.exists(p):
        return
    rows = {r["voice_path"]: r for r in csv.DictReader(open(p, encoding="utf-8"))}
    for r in out:
        s = rows.get(r["voice_path"])
        if s and r["voice"] in ("no", "silent"):
            r["speaker"], r["character"] = s["character"], CHARACTER.get(s["character"], s["character"])
            r["voice"], r["source"], r["spoken"] = "yes", "system-text", s["spoken"]
            r["emotion"], r["emo_alpha"] = tag(s["code"])


def add_barks(out):
    """Battle shouts written for the mod (casting/barks.txt); Memoria triggers them from BattleVoiceEffects.txt."""
    for character, text, path, code, n in build_barks.rows():
        emotion, alpha = tag(code)
        out.append({**dict.fromkeys(out[0], ""), "kind": "bark", "zone": build_barks.ZONE, "msg": str(n), "speaker": character,
                    "character": character, "source": "bark", "voice": "yes", "text": text, "voice_path": path,
                    "spoken": text, "emotion": emotion, "emo_alpha": alpha})


def tag(code):
    vec, alpha = emotion_todo.parse_code(code)
    return json.dumps(vec), alpha


CHOCOBOS = {"Choco", "Chocobo Gold", "Chocobo Navy", "Chocobo Red"}


# Sound effects written into the text (<BELCH!>, "Sniff.", "Zzz..."). A TTS voice reads the word aloud,
# so sounds are played from recordings, or spelled as something a voice can act.
# Only stand-alone interjections are touched ("you'll crash the ship" stays). Character tics that are
# meant to be said (Cid's gwok/ribbit, quacks, meows, kweh) are left alone.
SFX_VOCAL = [                      # {name} = real recording from VoiceMod/sfx spliced in by generate_lines.py
    (r"belch", "{belch}"),
    (r"burp", "{burp}"),
    (r"hiccup|hic", "Hic!"),
    (r"hack|cough", "{cough}"),
    (r"yawn", "{yawn}"),
    (r"pant", "Hah... hah..."),
    (r"huff|heave", "Hff... hff..."),
    (r"sigh", "Haah..."),
    (r"sniff\w*", "{sniff}"), (r"z{2,}\w*", "{snore}"), (r"thump", "{heartbeat}"), (r"rustle", "{rustle}"),
    (r"whisper", "{whisper}"), (r"wham", "{wham}"), (r"pow", "{pow}"), (r"whack", "{whack}"), (r"bam", "{bam}"),
    (r"tinkle", "{trickle}"),      # Zidane and Vivi answering the call of nature
]
_SFX_WORD = "|".join(p for p, _ in SFX_VOCAL)
_SFX_RUN = re.compile(rf"(?:(?<=^)|(?<=[.!?…,“\"(] ))((?:{_SFX_WORD})(?:[\s,.!?…-]+(?:{_SFX_WORD}))*)"
                      rf"(?:[.!?…]+(?=[\s”\")]|$)|(?=[”\")]|$))", re.I)   # must end the sentence


def _sfx_replace(run):
    word = re.match(r"[a-z]+", run.lower()).group(0)
    for pat, rep in SFX_VOCAL:
        if re.fullmatch(pat, word):
            return rep
    return ""


def sfx_text(t):
    orig = t
    t = re.sub(r"<([^<>]{1,40})>", lambda m: m.group(1) if not re.match(rf"(?:{_SFX_WORD})\b", m.group(1), re.I)
               else "\x00" + m.group(1) + "\x00", t)          # mark bracketed effects so they always match
    t = re.sub(r"\x00([^\x00]*)\x00", lambda m: _sfx_replace(m.group(1)), t)
    t = _SFX_RUN.sub(lambda m: _sfx_replace(m.group(1)), t)
    if t == orig:
        return t
    t = re.sub(r"\s+([,.!?…])", r"\1", t)
    t = re.sub(r"(\}|!|\.\.\.)[.!]+", r"\1", t)       # "{cough}." / "Hic!!" after an inserted sound
    t = re.sub(r"^([“\"(]?)[\s,]+", r"\1", t)      # ", Please" left where an effect opened the line
    return re.sub(r"\s+", " ", t).strip()


def croaks(t):
    """Cid as an oglop / frog: real croaks ({gwok}, {ribbit} from VoiceMod/sfx) instead of the spoken word."""
    t = re.sub(r"\bgwok-gwok\b", "{gwokgwok}", t, flags=re.I)
    t = re.sub(r"\bgwok\b", "{gwok}", t, flags=re.I)
    t = re.sub(r"\bribb(?:it\b|—)", "{ribbit}", t, flags=re.I)
    tok = r"(\{(?:gwok|gwokgwok|ribbit)\})"
    t = re.sub(rf"([\w’']) {tok}([.,!?]+)", r"\1\3 \2", t)      # "It was mine ribbit." -> "It was mine. {ribbit}"
    t = re.sub(rf"([\w’']) {tok}(?= )", r"\1, \2", t)           # mid-sentence: the voice breaks off for the croak
    return re.sub(rf"{tok}[.,!?]+", r"\1", t)


def tts_text(r):
    """Final text sent to the TTS engine: no quote marks, symbols or stage brackets."""
    t = r["spoken"]
    if r["character"] in CHOCOBOS:
        t = re.sub(r"\s*\([^)]*\)", "", t)          # keep "Kweh..." and drop the (translation)
    t = t.replace("“", "").replace("”", "").replace('"', "")
    t = re.sub(r"\bs/he[’']s\b", "they’re", t, flags=re.I)
    t = re.sub(r"\bs/he\b", "they", t, flags=re.I)
    t = re.sub(r"\bthey[’']s\b", "they’re", t)        # earlier passes produced "they’s"
    t = re.sub(r"\bhim/her\b", "them", t, flags=re.I)
    t = re.sub(r"\bhis/her\b", "their", t, flags=re.I)
    t = sfx_text(t)                                  # <BELCH!> -> {belch}, <Thump thump...> -> nothing
    t = re.sub(r"<([^<>]{1,40})>", r"\1", t)        # <Gwok!> <Ribbit> are spoken sounds
    t = t.replace("♥", "").replace("～", "").replace("─", "—").replace("★", "")
    if r["kind"] == "thought" or (t.startswith("(") and t.endswith(")")):
        t = t.strip("() ")
    t = re.sub(r"\s+([,.!?])", r"\1", t)            # "reaches , Cleyra" after a dropped name
    t = re.sub(r"(\w)\s+([’'](?:ll|s|re|ve|d|m|t)\b)", r"\1\2", t)   # "I ’ll" -> "I’ll"
    t = unabbreviate(t)
    if r["character"] == "Cid":
        t = croaks(t)
    return re.sub(r"\s+", " ", t).strip()


def default_spoken(r):
    text = re.sub(r"\s*\[options:.*\]$", "", r["text"]).strip()
    if r["voice"] == "letter":   # "From <sender> to <recipient>" header: names are run-time variables
        text = re.sub(r"^From (?:\S+ )?to (?:(?:Zidane|Dagger|Vivi|Steiner|Freya|Quina|Eiko|Amarant) )?", "", text)
    return text


def report_unspoken(out, refs, d):
    """List texts a script does show but nobody speaks (unspoken.csv).

    Scenes run by the map's background script (dreams, flashbacks, voices from nowhere) have no talker on
    screen, so the speaker cannot be read from the script: give those lines a voice in direction/system.csv.
    What should be left here is prompts, scene titles, item notices and debug text.
    """
    rows = [r for r in out if r["voice"] == "no" and r["source"] == "none" and refs.get((r["zone"], r["msg"]))
            and re.search(r"[a-z]{2}", r["text"])]
    with open(os.path.join(d, "unspoken.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["voice_path", "scripts", "text"])
        for r in rows:
            w.writerow([r["voice_path"], " ".join(sorted({x["script"] for x in refs[(r["zone"], r["msg"])]})), r["text"]])
    print("shown but not spoken:", len(rows), "boxes,", len({r["text"] for r in rows}), "texts (see unspoken.csv)")


def main(d):
    lines = list(csv.DictReader(open(os.path.join(d, "lines.csv"), encoding="utf-8")))
    refs = collections.defaultdict(list)
    for r in csv.DictReader(open(os.path.join(d, "speakers.csv"), encoding="utf-8")):
        refs[(r["zone"], r["msg"])].append(r)

    # Printed names per (map, entry) and per model, voted from lines that show a name.
    named = {(r["zone"], r["msg"]): r["speaker"] for r in lines
             if r["kind"] in ("dialogue", "choice") and r["speaker"] and r["speaker"] != "(unnamed)"}
    by_entry = collections.defaultdict(collections.Counter)
    by_model = collections.defaultdict(collections.Counter)
    for key, name in named.items():
        for ref in refs.get(key, []):
            by_entry[(ref["map"], ref["entry"])][name] += 1
            by_model[ref["model_desc"]][name] += 1

    def resolve(key):
        cands = collections.Counter()
        for ref in refs.get(key, []):
            desc = ref["model_desc"]
            if not desc or NON_SPEAKING_MODELS.match(desc):
                continue
            e = by_entry.get((ref["map"], ref["entry"]))
            if e:
                cands[(e.most_common(1)[0][0], "script-entry")] += 1
                continue
            m = by_model.get(desc)
            if m and m.most_common(1)[0][1] >= 0.9 * sum(m.values()):
                cands[(m.most_common(1)[0][0], "script-model")] += 1
            else:
                cands[(desc, "script-model")] += 1
        return cands.most_common(1)[0][0] if cands else (None, "none")

    battle = {}
    bpath = os.path.join(d, "battle_speakers.csv")
    if os.path.exists(bpath):
        for r in csv.DictReader(open(bpath, encoding="utf-8")):
            if r["speaker"] and r["speaker"] not in ("(scene script)", "Dummy"):
                battle[(r["battle"], r["msg"])] = (r["speaker"], "battle-" + r["how"])

    out = []
    for r in lines:
        key = (r["zone"], r["msg"])
        kind, speaker, text = r["kind"], r["speaker"], r["text"]
        source = "text" if speaker and speaker != "(unnamed)" else "none"
        if kind == "battle":
            speaker, source = battle.get(key, (speaker.replace(" (battle?)", ""), "battle-guess"))
        elif source == "none":
            sp, src = resolve(key)
            if sp:
                speaker, source = sp, src
            elif speaker == "(unnamed)":
                speaker = ""
        body = re.sub(r"\[options:.*\]$", "", text).strip()
        if kind == "choice" and not speaker:
            voice = "no"
        elif re.fullmatch(r"[.…!?\s]*", body):
            voice = "silent"
        elif body.startswith("From to") or "You have a letter" in body:
            voice = "letter" if body.startswith("From to") else "no"
        elif SYSTEM_RE.match(body) or not speaker:
            voice = "no"
        else:
            voice = "yes"
        character = CHARACTER.get(speaker, speaker) if speaker else ""
        out.append(dict(kind=kind, zone=r["zone"], msg=r["msg"], page=r["page"], speaker=speaker,
                        character=character, source=source, voice=voice, text=text, voice_path=r["voice_path"],
                        vars=r.get("vars", ""), spoken="", emotion="", emo_alpha=""))

    fix_battle(out)
    for r in out:
        r["character"] = CHARACTER.get(r["speaker"], r["speaker"]) if r["speaker"] else ""
        if not r["spoken"]:
            r["spoken"] = default_spoken(r)
    apply_direction(out, d)
    add_system_text(out, d)
    add_barks(out)
    for r in out:
        if r["character"] in CHARACTER_ALPHA and r.get("emotion"):
            r["emo_alpha"] = CHARACTER_ALPHA[r["character"]]
        if r["voice"] in ("yes", "letter"):
            r["spoken"] = tts_text(r)
            if not re.search(r"\w", r["spoken"]):
                r["voice"] = "silent"

    report_unspoken(out, refs, d)

    with open(os.path.join(d, "voice_lines.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader(); w.writerows(out)

    stats = collections.defaultdict(lambda: dict(lines=0, unique=set(), words=0, field=set(), battle=set(), names=collections.Counter()))
    for r in out:
        if r["voice"] != "yes":
            continue
        s = stats[r["character"]]
        s["lines"] += 1; s["unique"].add(r["text"]); s["words"] += len(r["text"].split())
        (s["battle"] if r["kind"] == "battle" else s["field"]).add(r["zone"])
        s["names"][r["speaker"]] += 1
    with open(os.path.join(d, "characters.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["character", "voiced_lines", "unique_lines", "words", "field_zones", "battles", "shown_as"])
        for c, s in sorted(stats.items(), key=lambda kv: -kv[1]["words"]):
            w.writerow([c, s["lines"], len(s["unique"]), s["words"], len(s["field"]), len(s["battle"]),
                        "; ".join(f"{n} ({k})" for n, k in s["names"].most_common(6))])
    vc = collections.Counter((r["kind"], r["voice"]) for r in out)
    src = collections.Counter(r["source"] for r in out if r["voice"] == "yes")
    print("rows", len(out), "characters", len(stats))
    print(sorted(vc.items()))
    print(dict(src))


if __name__ == "__main__":
    main(sys.argv[1])
