"""Cast every remaining character through the Voice Studio API.

Usage: python auto_cast.py <studio url> <bible.tsv> <context.jsonl> <log dir>
  (run with the analysis venv: needs faster-whisper and numpy; ffmpeg on PATH)

bible.tsv rows: name, mode, value
  voice  value = voice description -> design 2 candidates, keep the best by Whisper check
  alias  value = character whose voice is shared
  skip   value = reason (stored in the character notes, left uncast)
Characters that already have a voice in the studio are never touched (resumable).
"""
import csv, json, re, signal, subprocess, sys, time, urllib.error, urllib.request
import numpy as np

URL = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else ""   # also imported as a helper library
BIBLE, CONTEXT, LOGDIR = (sys.argv[2:5] + ["", "", "."])[:3]
_model = None
JOB = None  # studio job id, for the live page


def log(*a, level="info", character=None):
    msg = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(msg, flush=True)
    with open(f"{LOGDIR}/auto_cast.log", "a", encoding="utf-8") as f:
        f.write(msg + "\n")
    studio_post("/api/events", {"message": " ".join(str(x) for x in a).strip(), "level": level,
                                "source": "auto-cast", "character": character, "job_id": JOB})


def studio_post(path, body):
    """Best-effort report to the studio's live page; never stops the run."""
    try:
        req = urllib.request.Request(URL + path, method="POST", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")
    except Exception:
        return {}


def job_update(**fields):
    if JOB:
        studio_post(f"/api/jobs/{JOB}", fields)


def api(path, body=None, timeout=900):
    req = urllib.request.Request(URL + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    for attempt in range(25):                 # the studio refuses connections for a moment while it is redeployed
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
            break
        except urllib.error.URLError as e:
            if attempt == 24 or not isinstance(e.reason, (ConnectionRefusedError, ConnectionResetError)):
                raise
            time.sleep(5)
    return json.loads(data) if data[:1] in (b"{", b"[") else data


def words(s):
    return re.sub(r"[^a-z0-9' ]+", " ", s.lower().replace("’", "'")).split()


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(1, len(r))


def transcribe(wav_bytes):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel("small.en", device="cpu", compute_type="int8")
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         input=wav_bytes, capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, np.float32)
    segs, _ = _model.transcribe(audio, beam_size=5)
    return " ".join(s.text.strip() for s in segs), len(audio) / 16000.0


def clean_line(s):
    s = re.sub(r"\s*\[options:.*?\]", "", s)
    s = re.sub(r"\([^)]*\)", "", s)          # chocobo translations, stage directions
    s = s.replace("“", "").replace("”", "").replace("♥", "").replace("～", "")
    return re.sub(r"\s+", " ", s).strip()


def audition_text(ctx):
    """18-40 words from the character's own calmer lines."""
    pool = [clean_line(l) for l in ctx.get("calm", [])] + [clean_line(l) for l in ctx.get("samples", [])]
    pool = [p for p in pool if len(p.split()) >= 3 and not p.lower().startswith(("cannot hold", "current location"))]
    out, seen = [], set()
    for p in pool:
        if p in seen:
            continue
        seen.add(p)
        if len(" ".join(out + [p]).split()) > 40:
            continue
        out.append(p)
        if len(" ".join(out).split()) >= 18:
            break
    text = " ".join(out)
    return text if len(text.split()) >= 6 else ""


def score(cid, sample):
    wav = api(f"/audio/candidate/{cid}")
    heard, dur = transcribe(wav)
    w = wer(sample, heard)
    rate = len(words(sample)) / max(dur, 0.1)
    pace_penalty = 0 if 1.6 <= rate <= 4.2 else 0.3
    return w + pace_penalty, w, rate, heard


def cast_voice(char, desc, ctx):
    slug = char["slug"]
    sample = audition_text(ctx) if ctx else ""
    api(f"/api/characters/{slug}", {"description": desc, "sample_text": sample})
    ws = words(sample)
    checkable = bool(ws) and sum(w.startswith("kw") for w in ws) < len(ws) / 2  # chocobo "kweh" talk
    results = []
    for attempt in range(2):
        r = api(f"/api/characters/{slug}/design", {"n": 2, "source": "auto-cast"})
        for cid in r["candidates"]:
            # Without an audition text the server's default sentence is used; nothing to compare against.
            s, w, rate, heard = score(cid, sample) if checkable else (0.5, None, None, "")
            results.append((s, cid, w, rate, heard))
        best = min(results)
        if best[0] <= 0.35 or not checkable:
            break
        log(f"Retrying: best candidate so far WER {best[2]:.2f}, {best[3]:.1f} words/s", level="warn",
            character=char["name"])
    best = min(results)
    api(f"/api/candidates/{best[1]}/choose", {"by": "auto"})
    for s, cid, *_ in results:
        if cid != best[1]:
            api(f"/api/candidates/{cid}/reject", {})
    w = f"{best[2]:.2f}" if best[2] is not None else "n/a"
    rate = f"{best[3]:.1f}" if best[3] is not None else "n/a"
    log(f"cast {char['name']}: candidate {best[1]} WER {w} words/s {rate} heard: {best[4][:80]}",
        character=char["name"])


def main():
    bible = list(csv.DictReader(open(BIBLE, encoding="utf-8"), delimiter="\t"))
    ctx = {}
    for l in open(CONTEXT, encoding="utf-8"):
        d = json.loads(l)
        ctx[d["name"]] = d
    order = {n: i for i, n in enumerate(ctx)}  # context is sorted by line count
    chars = {c["name"]: c for c in api("/api/characters")}

    global JOB
    voices = sorted([r for r in bible if r["mode"] == "voice"], key=lambda r: order.get(r["name"], 9999))
    todo = [r for r in voices if chars.get(r["name"]) and not chars[r["name"]]["voice_name"]]
    others = [r for r in bible if r["mode"] != "voice" and chars.get(r["name"]) and not chars[r["name"]]["voice_name"]]
    JOB = studio_post("/api/jobs", {"name": "Auto-cast voices", "total": len(todo),
                                    "source": "auto-cast"}).get("id")
    done = 0
    try:
        for r in todo:
            c = chars[r["name"]]
            job_update(current=f"{r['name']}: designing and checking 2 candidate voices", done=done)
            t0 = time.time()
            try:
                cast_voice(c, r["value"], ctx.get(r["name"]))
            except Exception as e:
                log(f"ERROR {r['name']}: {e}", level="error", character=r["name"])
                continue
            finally:
                done += 1
            log(f"  [{done}/{len(todo)}] {time.time() - t0:.0f}s")
            job_update(done=done)
    except BaseException as e:
        stopped = isinstance(e, (KeyboardInterrupt, SystemExit))
        job_update(status="stopped" if stopped else "failed", message="stopped" if stopped else repr(e)[:300])
        log("run stopped" if stopped else f"run failed: {e!r}", level="warn" if stopped else "error")
        raise

    job_update(status="finished", done=done, current="", message=f"{done} voices designed")
    chars = {c["name"]: c for c in api("/api/characters")}
    JOB = studio_post("/api/jobs", {"name": "Link shared voices and skips", "total": len(others),
                                    "source": "auto-cast"}).get("id")
    done = 0
    for r in bible:
        c = chars.get(r["name"])
        if not c or c["voice_name"]:
            continue
        if r["mode"] == "alias":
            target = chars.get(r["value"])
            if not target or not target["voice_name"]:
                log(f"alias target not cast yet: {r['name']} -> {r['value']}")
                continue
            api(f"/api/characters/{c['slug']}", {"voice_name": target["voice_name"], "cast_status": "cast", "cast_by": "auto",
                                                  "description": f"Shares the voice of {r['value']}."})
            log(f"alias {r['name']} -> {r['value']}", character=r["name"])
        elif r["mode"] == "skip":
            api(f"/api/characters/{c['slug']}", {"notes": f"Not cast: {r['value']}"})
            log(f"skip {r['name']}: {r['value']}", character=r["name"])
        done += 1
        job_update(done=done)
    ncast = sum(1 for c in api("/api/characters") if c["voice_name"])
    job_update(status="finished", done=done, current="", message=f"{ncast} characters now have a voice")
    log("done")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # `kill` -> job marked stopped on the live page
    main()
