"""What the voice actually says: pronunciation fixes and real sound effects spliced into a line.

Shared by the studio (editing and regenerating lines in the browser) and the batch tools
(VoiceMod/tools/merge_speakers.py, generate_lines.py), so both produce the same audio.
"""
import io
import os
import random
import re
import subprocess
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
# In the studio image the clips sit next to the app; in the repository they are in VoiceMod/sfx.
SFX_DIR = next((d for d in (os.path.join(HERE, "sfx"), os.path.join(HERE, "..", "..", "sfx")) if os.path.isdir(d)), "")
SFX_TOKEN = re.compile(r"\{([a-z]+)\}")
GAP_S = 0.12


def effects():
    return sorted(f[:-4] for f in os.listdir(SFX_DIR) if f.endswith(".ogg")) if SFX_DIR else []


# The TTS server expands abbreviations before speaking: "No." -> "number", "Th-" -> "Thursday", "Mar." -> "March",
# "c-" -> "see", and dots glued to the next word -> "dot dot dot". Spellings below were tested on the real voices.
_STUTTER = re.compile(r"(?<![\w’'-])((?:(?:[bcdghjklmpqstw]|th)-)+)(?!kw)(?=([a-z]+))", re.I)


def _stutter(m):
    letters, word = m.group(1).split("-")[:-1], m.group(2)
    if not word.lower().startswith(letters[0].lower()):
        return m.group(0)
    if letters[0].lower() == "th":
        part = "tha"                                        # "Tha-Thanks"
    else:
        onset = re.match(r"[^aeiouy]*[aeiouy]", word, re.I)  # "Ca-can", "Do-Don’t", "Be-Behind"
        part = onset.group(0).lower() if onset else word
        part = "prin" if part == "pri" else part            # "Pri-" is read "pry"
    return "".join((part.capitalize() if l[0].isupper() else part) + "-" for l in letters)


# Screams: "Aaa" is expanded as AAA ("triple A"), "-gh" is read as "f", and long letter runs turn into gibberish.
SCREAMS = [(r"\ba{3,}(?=-?choo)", "Ahh"), (r"\ba{3,}\b", "Ahhh"), (r"\ba{3,}r+gh+\b", "Ahhh"), (r"\bwa{3,}h*\b", "Waaah"),
           (r"\bgra+g?h{1,}\b", "Graah"), (r"\bng?a{3,}\b", "Gaah"), (r"\bno{5,}\b", "Nooo"), (r"\bhe{3,}lp\b", "Help"),
           (r"\bho{3,}ld\b", "Hold"), (r"\be{3,}k\b", "Eek"), (r"\bo+w{3,}ch\b", "Ow"), (r"\bughua+\b", "Uh-waaah")]


def unabbreviate(t):
    for pat, rep in SCREAMS:
        t = re.sub(pat, rep, t, flags=re.I)
    t = re.sub(r"\bNo\. ?(?=\d)", "Number ", t)              # Black Waltz No. 2
    t = re.sub(r"\bNo\.+([!?])", r"No\1", t)
    t = re.sub(r"\bNo\.+\s*(?=\w)", "No, ", t)              # "No... It’s nothing." -> "No, It’s nothing."
    t = re.sub(r"\bNo\.+", "No", t)                         # a lone "No." (no stop, or it is "number" again)
    t = t.replace("Mar...cus,", "Marcus...")
    t = re.sub(r"\bTch\b", "Tsk", t)                        # read as the letters T-C-H
    t = re.sub(r"\bHff\b", "Hah", t, flags=re.I)
    t = re.sub(r"^1! 2! 3!", "One! Two! Three!", t)
    t = _STUTTER.sub(_stutter, t)
    return re.sub(r"(?<=\w)(\.{3,})(?=\w)", r"\1 ", t)       # "Man...it" -> "Man... it"


# Game names the voices get wrong. Applied only when speaking, so scripts and the studio keep the real spelling.
NAMES = [(r"\bIifa\b", "Eefa"),      # "EE-fa"; "Iifa" came out as "Tifa"
         (r"\bWr-Wraly", "Ra-Rally"),   # Garnet trying out the dwarves' "Rally-ho"
         (r"\bCid\b", "Sid")]       # now and then "Cid" was spelled out ("Regent City")


ORDINALS = dict(zip("I II III IV V VI VII VIII IX".split(),
                    "First Second Third Fourth Fifth Sixth Seventh Eighth Ninth".split()))


def pronounce(t):
    """The text as sent to the voice: abbreviations, screams and stutters respelled, game names as they sound."""
    t = unabbreviate(t)
    t = re.sub(r"\bCid (I(?=[,.])|II|III|IV|V|VI|VII|VIII|IX)\b", lambda m: "Cid the " + ORDINALS[m.group(1)], t)
    t = re.sub(r"\b1([,!.])\s*2([,!.])\s*3\b", r"One\1 two\2 three", t)      # a count read as letters otherwise
    for pat, rep in NAMES:
        t = re.sub(pat, rep, t)
    return t


def decode(src, sr, af=None):
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-i", "pipe:0" if isinstance(src, bytes) else src]
    if af:
        cmd += ["-af", af]
    cmd += ["-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, input=src if isinstance(src, bytes) else None, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32)


def to_wav(audio, sr):
    import numpy as np
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
    return buf.getvalue()


def pitch_factor(reference_wav):
    """Effects are adult recordings; raise them for high (child) voices so Eiko's yawn isn't a man's."""
    import numpy as np
    a = decode(reference_wav, 16000)
    fr, hop, f0s = 640, 160, []
    for i in range(0, len(a) - fr, hop):
        x = a[i:i + fr] - a[i:i + fr].mean()
        if np.sqrt((x ** 2).mean()) < 0.02:
            continue
        c = np.correlate(x, x, "full")[fr - 1:]
        k = 26 + int(np.argmax(c[26:266]))          # 60-600 Hz
        if c[k] > 0.5 * c[0]:
            f0s.append(16000 / k)
    return 1.3 if f0s and np.median(f0s) > 330 else 1.0


def speak_line(speak, voice, text, emotion, alpha, seed, pitch=1.0):
    """Return (wav bytes, words to check). speak(voice, text, emotion, alpha, seed) -> wav bytes.
    Text parts go to the TTS; {name} parts are effect recordings."""
    import numpy as np
    parts = SFX_TOKEN.split(text)
    if len(parts) == 1:
        return speak(voice, text, emotion, alpha, seed), text
    pieces, words, sr = [], [], 24000
    pitch *= random.Random(seed).uniform(0.94, 1.06)      # no two croaks exactly alike
    for i, p in enumerate(parts):
        if i % 2 == 0:
            p = p.strip()
            if not re.search(r"\w", p):
                continue
            wav = speak(voice, p, emotion, alpha, seed)
            sr = int.from_bytes(wav[24:28], "little") if wav[:4] == b"RIFF" else sr
            pieces.append(("tts", wav)); words.append(p)
        else:
            pieces.append(("sfx", os.path.join(SFX_DIR, p + ".ogg")))
    audio, gap = [], np.zeros(int(GAP_S * sr), np.float32)
    for kind, src in pieces:
        if kind == "sfx" and not os.path.exists(src):
            raise FileNotFoundError(f"missing sound effect {src}")
        a = decode(src, sr) if kind == "tts" else decode(src, sr, f"asetrate={int(48000 * pitch)},aresample=48000")
        if audio:
            audio.append(gap)
        audio.append(a)
    return to_wav(np.concatenate(audio), sr), " ".join(words)
