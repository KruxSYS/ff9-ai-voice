"""Generate voice takes for whole scenes through the TTS server, checked by Whisper, stored in the studio.

Usage: python generate_lines.py <studio url> <voice_lines.csv> <log dir> <scene> [<scene> ...] [--redo] [--workers N]
                                 [--lines <file of recording ids>]   (regenerate just those, e.g. after a text fix)
  scene: z<zone> (field) or b<battle id>, as in emotion_todo.tsv, e.g. z2 z33 b1
  (run with the analysis venv: faster-whisper, numpy; ffmpeg on PATH; TTS_URL / TTS_KEY in the environment)

For every recording (unique character + text) spoken in the scenes, in game order:
  synthesize with the character's saved voice and the line's emotion, transcribe, score
  (word error rate + speaking-rate sanity), retry with a new seed while the score is bad,
  upload every attempt to the studio and make the best one current.
Lines that already have a take are skipped unless --redo. Progress shows on the studio's live page.
"""
import concurrent.futures as cf
import csv, hashlib, json, os, random, re, signal, subprocess, sys, threading, time, urllib.error, urllib.request, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auto_cast as ac   # shared: words(), wer(), transcribe(), studio_post()  (reads argv for URL/log dir)

MAX_TRIES = 3
REBUILD_EVERY = 500   # new takes between download-zip rebuilds
GOOD = 0.2            # score at or below this is accepted at once
TTS_URL = os.environ.get("TTS_URL", "").rstrip("/")
TTS_KEY = os.environ.get("TTS_KEY", "")
_whisper_lock = threading.Lock()
_log_lock = threading.Lock()
STOP = threading.Event()
SLUGS = {}


def line_id(character, text):
    return hashlib.sha1(f"{character}\0{text}".encode("utf-8")).hexdigest()[:12]


def log(msg, level="info", character=None):
    line = time.strftime("%H:%M:%S ") + msg
    with _log_lock:
        print(line, flush=True)
        with open(os.path.join(LOGDIR, "generate.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    ac.studio_post("/api/events", {"message": msg, "level": level, "source": "generate", "character": character,
                                   "job_id": ac.JOB})


def studio(req, timeout):
    """Call the studio, waiting up to two minutes if it is restarting (a deploy refuses connections briefly)."""
    for attempt in range(25):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.URLError as e:
            if attempt == 24 or not isinstance(e.reason, (ConnectionRefusedError, ConnectionResetError)):
                raise
            time.sleep(5)


def get(path):
    return json.loads(studio(URL + path, 60))


def post(path, body):
    req = urllib.request.Request(URL + path, method="POST", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(studio(req, 60) or b"{}")


def upload_take(lid, wav, meta):
    boundary = uuid.uuid4().hex
    parts = [f"--{boundary}\r\nContent-Disposition: form-data; name=\"meta\"\r\n\r\n{json.dumps(meta)}\r\n".encode(),
             f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"take.wav\"\r\n"
             f"Content-Type: audio/wav\r\n\r\n".encode(), wav, f"\r\n--{boundary}--\r\n".encode()]
    req = urllib.request.Request(f"{URL}/api/lines/{lid}/takes", method="POST", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    return json.loads(studio(req, 120))["take_id"]


def speak(voice, text, emotion, alpha, seed):
    body = {"voice": voice, "text": text, "seed": seed}
    if emotion:
        body["emotion"] = emotion
    if alpha is not None:
        body["emo_alpha"] = alpha
    req = urllib.request.Request(TTS_URL + "/v1/tts", method="POST", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {TTS_KEY}"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return r.read()


DIALECT = [(r"\b(?:tha-)+(?=th)", ""), (r"\b(?:([a-z]{1,4})-)+(?=\1)", ""),   # stutters: "ca-can", "tha-thanks"
           (r"(?<!\w)'cause\b", "because"), (r"(?<!\w)'em\b", "them"), (r"\b(\w+)in'(?=[\s.,!?]|$)", r"\1ing"),
           (r"\bya\b", "you"), (r"\byer\b", "your"), (r"\bgonna\b", "going to"), (r"\bwanna\b", "want to"),
           (r"\bgotta\b", "got to"), (r"\bkinda\b", "kind of"), (r"\bdunno\b", "don't know"),
           (r"\bain't\b", "isn't"), (r"\bok\b", "okay"),
           (r"\b(\w{3,}[^aeiouy\s'])'d\b", r"\1ed"),   # stage verse: "escap'd" -> "escaped"
           (r"\bwhut\b", "what"), (r"\bpardner\b", "partner"), (r"\bhafta\b", "have to"),
           (r"\balright\b", "all right"), (r"\b(what|where|who|how)'re\b", r"\1 are"),
           (r"\b(what|where|who|how|that|it)'s\b", r"\1 is"),
           # laughs, growls, stutters and fillers: Whisper drops or respells them, so ignore them both sides
           (r"\b(?:[a-z]-)+(?=[a-z])", ""),
           (r"\b(?:he(?:he)+|ha(?:ha)*|ho(?:ho)*|heh|hah|gr+r*|hmph|hm+|huh|aha|uh-huh|uh|um|ah+|oh+|whoa|wow|ugh|"
            r"argh|hey|kupo|gwok|ribbit)\b", "")]


def norm(s):
    """Whisper writes dialect in standard spelling ("playin'" -> "playing"); compare both forms on equal terms."""
    s = " " + s.lower().replace("’", "'").replace("‘", "'") + " "
    for pat, rep in DIALECT:
        s = re.sub(pat, rep, s)
    return s


# ---- real sound effects spliced into lines: "{belch}", "{cough} I'm dying to get back in the castle!"
SFX_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sfx")
SFX_TOKEN = re.compile(r"\{([a-z]+)\}")
GAP_S = 0.12
_pitch_cache = {}


def decode(src, sr, af=None):
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-i", "pipe:0" if isinstance(src, bytes) else src]
    if af:
        cmd += ["-af", af]
    cmd += ["-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, input=src if isinstance(src, bytes) else None, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32)


def to_wav(audio, sr):
    import io, wave, numpy as np
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
    return buf.getvalue()


def sfx_pitch(character, slugs):
    """Effects are adult recordings; raise them for high (child) voices so Eiko's yawn isn't a man's."""
    if character not in _pitch_cache:
        import numpy as np
        factor = 1.0
        try:
            with urllib.request.urlopen(f"{URL}/audio/voice/{slugs[character]}", timeout=60) as r:
                a = decode(r.read(), 16000)
            fr, hop, f0s = 640, 160, []
            for i in range(0, len(a) - fr, hop):
                x = a[i:i + fr] - a[i:i + fr].mean()
                if np.sqrt((x ** 2).mean()) < 0.02:
                    continue
                c = np.correlate(x, x, "full")[fr - 1:]
                k = 26 + int(np.argmax(c[26:266]))          # 60-600 Hz
                if c[k] > 0.5 * c[0]:
                    f0s.append(16000 / k)
            if f0s and np.median(f0s) > 330:
                factor = 1.3
        except Exception:
            pass
        _pitch_cache[character] = factor
    return _pitch_cache[character]


def speak_line(voice, text, emotion, alpha, seed, pitch=1.0):
    """Return (wav bytes, words to check). Text parts go to the TTS; {name} parts are effect recordings."""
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


def checkable(text):
    ws = ac.words(text)
    if len(ws) < 3:
        return False        # "Ugh...", "!!!?", names: Whisper is unreliable on these
    return sum(w.startswith(("kw", "kup")) for w in ws) < len(ws) / 2   # chocobo / moogle noises


MISREAD = re.compile(r"\b(number|thursday|triple|dot dot|dot, dot)\b", re.I)   # abbreviations the TTS server expands


def score(text, wav):
    with _whisper_lock:
        heard, dur = ac.transcribe(wav)
    n = len(ac.words(text))
    rate = n / max(dur, 0.1)
    w = min(ac.wer(text, heard), ac.wer(norm(text), norm(heard)))
    pace = 0 if 1.3 <= rate <= 4.8 else 0.3
    misread = 1 if MISREAD.search(heard) and not MISREAD.search(text) else 0
    return w + pace + misread, w, rate, heard, dur


def generate(rec, voices, redo=False):
    lid, character = rec["id"], rec["character"]
    if STOP.is_set():
        return "stopped"
    line = get(f"/api/lines/{lid}")
    if not redo and line["status"] in ("generated", "approved"):
        return "skip"
    voice = voices.get(character)
    if not voice:
        log(f"No voice for {character}; skipped “{line['spoken_text'][:60]}”", "warn", character)
        return "novoice"
    text = line["spoken_text"]
    emotion = json.loads(line["emotion"]) if line["emotion"] else None
    has_sfx = bool(SFX_TOKEN.search(text))
    pitch = sfx_pitch(character, SLUGS) if has_sfx else 1.0
    words_only = SFX_TOKEN.sub(" ", text).strip()
    check = checkable(words_only)
    tries = []
    for attempt in range(MAX_TRIES if re.search(r"\w", words_only) else 1):   # effect-only lines: one take
        if STOP.is_set():
            return "stopped"
        seed = random.randint(1, 2**31 - 1)
        t0 = time.time()
        wav, said = speak_line(voice, text, emotion, line["emo_alpha"], seed, pitch)
        gen_s = time.time() - t0
        if check:
            s, w, rate, heard, dur = score(said, wav)
            if has_sfx and rate < 1.3:
                s -= 0.3                                  # the effect's length is not slow speech
        else:
            s, w, rate, heard, dur = 0.0, None, None, "", None
        take = upload_take(lid, wav, dict(seed=seed, emotion=line["emotion"], emo_alpha=line["emo_alpha"],
                                          asr_text=heard, wer=w, duration=dur))
        tries.append((s, take, w, rate, heard, gen_s))
        if s <= GOOD:
            break
    best = min(tries)
    post(f"/api/lines/{lid}/current/{best[1]}", {})
    if best[0] > GOOD:
        log(f"Best of {len(tries)} still off (WER {best[2]:.2f}, {best[3]:.1f} w/s): “{text[:60]}” heard “{best[4][:60]}”",
            "warn", character)
        return "flagged"
    return "ok"


def main():
    global URL, LOGDIR
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    redo = "--redo" in sys.argv
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 2
    if "--workers" in sys.argv:
        args.remove(str(workers))
    only = None
    if "--lines" in sys.argv:                 # file with one recording id per line: regenerate exactly these
        lines_file = sys.argv[sys.argv.index("--lines") + 1]
        args.remove(lines_file)
        only = {l.strip() for l in open(lines_file, encoding="utf-8") if l.strip()}
        redo = True
    URL, csv_path, LOGDIR, scenes = args[0].rstrip("/"), args[1], args[2], set(args[3:])
    ac.URL = URL
    if not (TTS_URL and TTS_KEY):
        sys.exit("TTS_URL / TTS_KEY not set")

    rows = [r for r in csv.DictReader(open(csv_path, encoding="utf-8"))
            if r["voice"] in ("yes", "letter") and r["zone"].isdigit()
            and (("b" if r["kind"] == "battle" else "z") + r["zone"]) in scenes]
    order = {s: i for i, s in enumerate(args[3:])}
    rows.sort(key=lambda r: (order[("b" if r["kind"] == "battle" else "z") + r["zone"]], int(r["msg"]), r["page"]))
    recs, seen = [], set()
    for r in rows:
        lid = line_id(r["character"], r["text"])
        if lid not in seen:
            seen.add(lid)
            recs.append(dict(id=lid, character=r["character"]))
    if only is not None:
        recs = [r for r in recs if r["id"] in only]
    chars = get("/api/characters")
    voices = {c["name"]: c["voice_name"] for c in chars if c["voice_name"]}
    SLUGS.update({c["name"]: c["slug"] for c in chars})

    job = ac.studio_post("/api/jobs", {"name": f"Generate {' '.join(args[3:])}", "total": len(recs), "source": "generate"})
    ac.JOB = job.get("id")
    log(f"Generating {len(recs)} recordings for {' '.join(args[3:])} with {workers} workers")

    def on_term(*_):
        STOP.set()
    signal.signal(signal.SIGTERM, on_term)

    counts, t0, done_n, new_takes = {}, time.time(), 0, 0
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(generate, r, voices, redo): r for r in recs}
        for fut in cf.as_completed(futs):
            r = futs[fut]
            try:
                res = fut.result()
            except Exception as e:
                res = "error"
                log(f"Failed {r['id']}: {e}", "error", r["character"])
            counts[res] = counts.get(res, 0) + 1
            done_n += 1
            per = (time.time() - t0) / done_n
            ac.studio_post(f"/api/jobs/{ac.JOB}", {"done": done_n, "current": r["character"],
                                                   "message": f"{per:.1f}s/line, {counts}"})
            if done_n % 100 == 0:
                log(f"{done_n}/{len(recs)} done, {per:.1f}s per line, {counts}")
            if res in ("ok", "flagged"):
                new_takes += 1
                if new_takes % REBUILD_EVERY == 0:   # keep the studio's download zip close to progress
                    ac.studio_post("/api/release/build", {})
    status = "stopped" if STOP.is_set() else "finished"
    if new_takes:
        ac.studio_post("/api/release/build", {})
    ac.studio_post(f"/api/jobs/{ac.JOB}", {"status": status, "message": str(counts)})
    log(f"{status}: {counts} in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
