"""FF9 Voice Studio: browse characters and their voices, listen to takes, approve or reject lines."""
import io
import json
import os
import random
import re
import secrets
import threading
import time
import wave
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from . import db, importer, release, speech, tts

HERE = os.path.dirname(__file__)
TAKES_DIR = os.path.join(db.DATA_DIR, "takes")
CAND_DIR = os.path.join(db.DATA_DIR, "candidates")
REF_DIR = os.path.join(db.DATA_DIR, "refs")
PAGE_SIZE = 100
STATUSES = ["pending", "generated", "approved", "rejected"]
TIERS = ["party", "major", "supporting", "bit"]
VOICE_NAME_RE = re.compile(r"[a-z0-9_-]{1,64}")
EMOTIONS = ["happy", "angry", "sad", "afraid", "disgusted", "melancholic", "surprised", "calm"]

PASSWORD = os.environ.get("STUDIO_PASSWORD", "")
security = HTTPBasic(auto_error=False)


def auth(creds: HTTPBasicCredentials | None = Depends(security)):
    if not PASSWORD:
        return
    if creds is None or not secrets.compare_digest(creds.password.encode(), PASSWORD.encode()):
        raise HTTPException(401, "auth required", headers={"WWW-Authenticate": "Basic"})


app = FastAPI(title="FF9 Voice Studio", dependencies=[Depends(auth)])
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))


def _qs(params, **changes):
    merged = {k: v for k, v in {**params, **changes}.items() if v not in (None, "")}
    return urlencode(merged)


templates.env.globals["qs"] = _qs
templates.env.globals["studio_config"] = {"effects": speech.effects(), "emotions": EMOTIONS}


def _asset_version():
    """Changes whenever a static file changes, so browsers fetch new JS/CSS after a deploy."""
    h = 0
    static = os.path.join(HERE, "static")
    for f in sorted(os.listdir(static)):
        st = os.stat(os.path.join(static, f))
        h = (h * 31 + int(st.st_mtime) + st.st_size) % 10**9
    return str(h)


templates.env.globals["v"] = _asset_version()


@app.on_event("startup")
def startup():
    for d in (TAKES_DIR, CAND_DIR, REF_DIR):
        os.makedirs(d, exist_ok=True)
    db.init()
    con = db.connect()
    empty = con.execute("SELECT COUNT(*) FROM lines").fetchone()[0] == 0
    con.close()
    if empty:
        importer.run()
    log_event("Studio started")
    if not os.path.exists(RELEASE_ZIP) and q1("SELECT 1 FROM lines WHERE status IN ('generated','approved') LIMIT 1"):
        start_release_build("first build")


# ---------------------------------------------------------------- helpers

def q(sql, args=()):
    con = db.connect()
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def q1(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def execute(sql, args=()):
    con = db.connect()
    try:
        with con:
            cur = con.execute(sql, args)
            return cur.lastrowid
    finally:
        con.close()


EVENT_KEEP = 20000
LEVELS = ("info", "warn", "error")


def log_event(message, level="info", source="studio", character=None, job_id=None):
    """Append to the live activity log (shown on /live). Never raises."""
    try:
        con = db.connect()
        with con:
            cur = con.execute("INSERT INTO events(ts, source, level, message, character, job_id) VALUES (?,?,?,?,?,?)",
                              (time.time(), source[:40], level if level in LEVELS else "info", message[:2000],
                               character, job_id))
            if cur.lastrowid % 500 == 0:
                con.execute("DELETE FROM events WHERE id <= ?", (cur.lastrowid - EVENT_KEEP,))
        con.close()
    except Exception:
        pass


def character_or_404(slug):
    c = q1("SELECT * FROM characters WHERE slug=?", (slug,))
    if not c:
        raise HTTPException(404, "no such character")
    return c


def line_or_404(lid):
    line = q1("SELECT * FROM lines WHERE id=?", (lid,))
    if not line:
        raise HTTPException(404, "no such line")
    return line


def wav_duration(data):
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return None


def character_stats(where="c.active=1", args=()):
    return q(f"""
        SELECT c.*, COUNT(l.id) AS lines, COALESCE(SUM(l.words),0) AS words,
               COALESCE(SUM(l.occurrences),0) AS occurrences,
               SUM(l.status='generated') AS generated, SUM(l.status='approved') AS approved,
               SUM(l.status='rejected') AS rejected
        FROM characters c LEFT JOIN lines l ON l.character=c.name AND l.active=1
        WHERE {where} GROUP BY c.slug""", args)


def voice_owners():
    """voice_name -> name of the character the voice was designed for."""
    return {r["slug"]: r["name"] for r in q("SELECT slug, name FROM characters")}


def totals():
    t = q1("""SELECT COUNT(*) AS lines, COALESCE(SUM(words),0) AS words, COALESCE(SUM(occurrences),0) AS files,
                     SUM(status='generated') AS generated, SUM(status='approved') AS approved,
                     SUM(status='rejected') AS rejected FROM lines WHERE active=1""")
    t["characters"] = q1("SELECT COUNT(*) AS n FROM characters WHERE active=1")["n"]
    t["cast"] = q1("SELECT COUNT(*) AS n FROM characters WHERE active=1 AND voice_name IS NOT NULL")["n"]
    t["auto"] = q1("SELECT COUNT(*) AS n FROM characters WHERE active=1 AND voice_name IS NOT NULL AND cast_by='auto'")["n"]
    return t


def line_filters(params, base_where="l.active=1", base_args=()):
    where, args = [base_where], list(base_args)
    if params.get("status") in STATUSES:
        where.append("l.status=?"); args.append(params["status"])
    if params.get("kind"):
        where.append("l.kind=?"); args.append(params["kind"])
    if params.get("source"):
        where.append("l.source=?"); args.append(params["source"])
    if params.get("edited") == "1":
        where.append("l.edited=1")
    elif params.get("edited") == "stale":
        where.append("""EXISTS (SELECT 1 FROM takes k WHERE k.id=l.current_take AND k.spoken IS NOT NULL AND
                        (k.spoken, COALESCE(k.emotion, ''), COALESCE(k.emo_alpha, -1)) !=
                        (l.spoken_text, COALESCE(l.emotion, ''), COALESCE(l.emo_alpha, -1)))""")
    if params.get("q"):
        where.append("(l.text LIKE ? OR l.spoken_text LIKE ? OR l.id=?)")
        args += [f"%{params['q']}%", f"%{params['q']}%", params["q"]]
    return " AND ".join(where), args


def attach_takes(lines):
    ids = [l["current_take"] for l in lines if l.get("current_take")]
    takes = {}
    if ids:
        marks = ",".join("?" * len(ids))
        takes = {t["id"]: t for t in q(f"SELECT * FROM takes WHERE id IN ({marks})", ids)}
    counts = {}
    lids = [l["id"] for l in lines]
    if lids:
        marks = ",".join("?" * len(lids))
        counts = {r["line_id"]: r["n"] for r in q(
            f"SELECT line_id, COUNT(*) AS n FROM takes WHERE line_id IN ({marks}) GROUP BY line_id", lids)}
        paths = {}
        for r in q(f"SELECT line_id, voice_path FROM targets WHERE line_id IN ({marks}) ORDER BY voice_path", lids):
            paths.setdefault(r["line_id"], []).append(r["voice_path"])
    for l in lines:
        l["take"] = takes.get(l.get("current_take"))
        l["take_count"] = counts.get(l["id"], 0)
        l["paths"] = paths.get(l["id"], []) if lids else []
        k = l["take"]
        l["needs_take"] = bool(k and k["spoken"] is not None and
                               (k["spoken"], k["emotion"], k["emo_alpha"]) != (l["spoken_text"], l["emotion"], l["emo_alpha"]))
        l["emotion_dict"] = json.loads(l["emotion"]) if l.get("emotion") else {}
    return lines


def page_of(params):
    try:
        return max(1, int(params.get("page", 1)))
    except ValueError:
        return 1


# ---------------------------------------------------------------- pages

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    p = dict(request.query_params)
    where, args = ["c.active=1"], []
    if p.get("tier") in TIERS:
        where.append("c.tier=?"); args.append(p["tier"])
    if p.get("q"):
        where.append("(c.name LIKE ? OR c.shown_as LIKE ?)"); args += [f"%{p['q']}%"] * 2
    if p.get("cast") == "yes":
        where.append("c.voice_name IS NOT NULL")
    elif p.get("cast") in ("manual", "auto"):
        where.append("c.voice_name IS NOT NULL AND c.cast_by=?"); args.append(p["cast"])
    elif p.get("cast") == "shared":
        where.append("c.voice_name IS NOT NULL AND c.voice_name != c.slug")
    elif p.get("cast") == "no":
        where.append("c.voice_name IS NULL")
    chars = character_stats(" AND ".join(where), args)
    order = {t: i for i, t in enumerate(TIERS)}
    sort = p.get("sort", "tier")
    if sort == "name":
        chars.sort(key=lambda c: c["name"].lower())
    elif sort == "lines":
        chars.sort(key=lambda c: -c["lines"])
    else:
        chars.sort(key=lambda c: (order.get(c["tier"], 9), -c["words"]))
    owners = voice_owners()
    return templates.TemplateResponse(request, "index.html", dict(
        chars=chars, totals=totals(), params=p, tiers=TIERS, owners=owners))


@app.get("/c/{slug}", response_class=HTMLResponse)
def character_page(request: Request, slug: str):
    c = character_or_404(slug)
    p = dict(request.query_params)
    where, args = line_filters(p, "l.active=1 AND l.character=?", (c["name"],))
    total = q1(f"SELECT COUNT(*) AS n FROM lines l WHERE {where}", args)["n"]
    page = page_of(p)
    lines = q(f"SELECT * FROM lines l WHERE {where} ORDER BY l.order_key LIMIT ? OFFSET ?",
              args + [PAGE_SIZE, (page - 1) * PAGE_SIZE])
    stats = character_stats("c.slug=?", (slug,))[0]
    cands = q("SELECT * FROM candidates WHERE character=? ORDER BY created DESC", (c["name"],))
    sources = [r["source"] for r in q("SELECT DISTINCT source FROM lines WHERE character=? AND active=1", (c["name"],))]
    kinds = [r["kind"] for r in q("SELECT DISTINCT kind FROM lines WHERE character=? AND active=1", (c["name"],))]
    return templates.TemplateResponse(request, "character.html", dict(
        c=c, stats=stats, lines=attach_takes(lines), total=total, page=page, pages=(total - 1) // PAGE_SIZE + 1,
        params=p, statuses=STATUSES, sources=sources, kinds=kinds, cands=cands, emotions=EMOTIONS,
        tts_ok=tts.configured(), owner=voice_owners().get(c["voice_name"])))


@app.get("/scenes", response_class=HTMLResponse)
def scenes(request: Request):
    zones = q("""SELECT t.zone AS zone, t.kind = 'battle' AS battle, COUNT(DISTINCT t.line_id) AS lines,
                        COUNT(DISTINCT l.character) AS characters,
                        SUM(l.status='generated') AS generated, SUM(l.status='approved') AS approved
                 FROM targets t JOIN lines l ON l.id=t.line_id AND l.active=1
                 GROUP BY t.zone, battle ORDER BY battle, CAST(t.zone AS INTEGER)""")
    return templates.TemplateResponse(request, "scenes.html", dict(zones=zones, totals=totals()))


@app.get("/s/{kind}/{zone}", response_class=HTMLResponse)
def scene(request: Request, kind: str, zone: str):
    battle = kind == "battle"
    rows = q(f"""SELECT l.*, t.msg AS t_msg, t.page AS t_page, t.voice_path AS t_path, c.slug AS slug
                 FROM targets t JOIN lines l ON l.id=t.line_id AND l.active=1
                 JOIN characters c ON c.name=l.character
                 WHERE t.zone=? AND (t.kind='battle')={int(battle)} ORDER BY t.msg, t.page""", (zone,))
    return templates.TemplateResponse(request, "scene.html", dict(
        zone=zone, battle=battle, lines=attach_takes(rows), statuses=STATUSES))


@app.get("/lines", response_class=HTMLResponse)
def all_lines(request: Request):
    p = dict(request.query_params)
    where, args = line_filters(p)
    if p.get("tier") in TIERS:
        where += " AND c.tier=?"; args.append(p["tier"])
    total = q1(f"SELECT COUNT(*) AS n FROM lines l JOIN characters c ON c.name=l.character WHERE {where}", args)["n"]
    page = page_of(p)
    lines = q(f"""SELECT l.*, c.slug AS slug FROM lines l JOIN characters c ON c.name=l.character WHERE {where}
                  ORDER BY l.updated DESC, l.order_key LIMIT ? OFFSET ?""", args + [PAGE_SIZE, (page - 1) * PAGE_SIZE])
    sources = [r["source"] for r in q("SELECT DISTINCT source FROM lines WHERE active=1")]
    return templates.TemplateResponse(request, "lines.html", dict(
        lines=attach_takes(lines), total=total, page=page, pages=(total - 1) // PAGE_SIZE + 1, params=p,
        statuses=STATUSES, sources=sources, tiers=TIERS, totals=totals()))


# ---------------------------------------------------------------- audio

@app.get("/audio/take/{take_id}")
def take_audio(take_id: int):
    t = q1("SELECT * FROM takes WHERE id=?", (take_id,))
    if not t or not os.path.exists(os.path.join(db.DATA_DIR, t["file"])):
        raise HTTPException(404)
    return FileResponse(os.path.join(db.DATA_DIR, t["file"]), media_type="audio/wav")


@app.get("/audio/candidate/{cid}")
def candidate_audio(cid: str):
    c = q1("SELECT * FROM candidates WHERE id=?", (cid,))
    if not c:
        raise HTTPException(404)
    return FileResponse(os.path.join(db.DATA_DIR, c["file"]), media_type="audio/wav")


@app.get("/audio/voice/{slug}")
def voice_audio(slug: str, refresh: int = 0):
    c = character_or_404(slug)
    if not c["voice_name"] or not VOICE_NAME_RE.fullmatch(c["voice_name"]):
        raise HTTPException(404, "character has no voice yet")
    path = os.path.join(REF_DIR, f"{c['voice_name']}.wav")
    if refresh or not os.path.exists(path):
        try:
            data = tts.voice_audio(c["voice_name"])
        except Exception as e:
            raise HTTPException(502, f"TTS server: {e}")
        with open(path, "wb") as f:
            f.write(data)
    return FileResponse(path, media_type="audio/wav")


# ---------------------------------------------------------------- API (UI + pipeline)

@app.get("/healthz")
def healthz():
    con = db.connect()
    con.execute("SELECT 1").fetchone()
    con.close()
    return {"ok": True}


@app.get("/api/status")
def api_status():
    out = {"totals": totals(), "tts_configured": tts.configured(),
           "imported": (q1("SELECT value FROM meta WHERE key='imported'") or {}).get("value")}
    try:
        out["tts"] = tts.health()
    except Exception as e:
        out["tts"] = {"error": str(e)}
    return out


@app.post("/api/import")
def api_import():
    stats = importer.run()
    log_event(f"Script re-imported: {stats}")
    return stats


@app.get("/api/characters")
def api_characters():
    return character_stats()


@app.get("/api/lines")
def api_lines(request: Request):
    p = dict(request.query_params)
    where, args = line_filters(p)
    if p.get("character"):
        where += " AND l.character=?"; args.append(p["character"])
    limit = min(int(p.get("limit", 500)), 5000)
    offset = int(p.get("offset", 0))
    return q(f"SELECT * FROM lines l WHERE {where} ORDER BY l.order_key LIMIT ? OFFSET ?", args + [limit, offset])


@app.get("/api/lines/{lid}")
def api_line(lid: str):
    line = attach_takes([line_or_404(lid)])[0]
    line["takes"] = q("SELECT * FROM takes WHERE line_id=? ORDER BY id DESC", (lid,))
    return line


@app.post("/api/lines/{lid}/status")
async def api_line_status(lid: str, request: Request):
    body = await request.json()
    line = line_or_404(lid)
    status = body.get("status")
    if status not in STATUSES:
        raise HTTPException(400, f"status must be one of {STATUSES}")
    execute("UPDATE lines SET status=?, note=COALESCE(?, note), updated=? WHERE id=?",
            (status, body.get("note"), time.time(), lid))
    if status == "rejected" or line["status"] == "rejected":
        takes_changed()
    if status in ("approved", "rejected"):
        line = line_or_404(lid)
        note = f" ({body['note']})" if body.get("note") else ""
        log_event(f"Line {status}{note}: “{line['text'][:70]}”", level="warn" if status == "rejected" else "info",
                  source="review", character=line["character"])
    return {"ok": True, "status": status}


@app.post("/api/lines/{lid}/direction")
async def api_line_direction(lid: str, request: Request):
    """Edit what a line says and how: {spoken_text?, emotion?: {name: 0..1}, emo_alpha?} or {reset: true}.
    Edits survive script re-imports; reset goes back to the script's version."""
    body = await request.json()
    line = line_or_404(lid)
    if body.get("reset"):
        text, emotion, alpha, edited = line["script_text"] or line["spoken_text"], line["script_emotion"], line["script_alpha"], 0
    else:
        text = re.sub(r"\s+", " ", str(body.get("spoken_text", line["spoken_text"]))).strip()
        if not re.search(r"\w", text):
            raise HTTPException(400, "the line needs at least one word or sound effect")
        if len(text) > 2000:
            raise HTTPException(400, "the line is too long (2000 characters at most)")
        rest = re.sub(r"\{(" + "|".join(speech.effects()) + r")\}", "", text)
        stray = re.search(r"\{[^{}\s]*\}?|\}", rest)
        if stray:
            raise HTTPException(400, f"“{stray.group(0)}” is not a sound effect; use one of "
                                     + ", ".join(f"{{{e}}}" for e in speech.effects()))
        emotion, alpha, edited = line["emotion"], line["emo_alpha"], 1
        try:
            if "emotion" in body:
                given = {k: float(v) for k, v in (body["emotion"] or {}).items()}
                bad = [k for k, v in given.items() if k not in EMOTIONS or not 0 <= v <= 1]
                if bad:
                    raise HTTPException(400, f"bad emotion values: {bad}")
                emotion = json.dumps({k: v for k, v in given.items() if v > 0}) if any(given.values()) else None
            if body.get("emo_alpha") is not None:
                alpha = min(1.0, max(0.0, float(body["emo_alpha"])))
        except (TypeError, ValueError, AttributeError):
            raise HTTPException(400, "emotion strengths must be numbers from 0 to 1")
    changed = (text, emotion, alpha) != (line["spoken_text"], line["emotion"], line["emo_alpha"])
    if changed or body.get("reset"):
        now = time.time()
        execute("""UPDATE lines SET spoken_text=?, emotion=?, emo_alpha=?, words=?, edited=?, updated=?
                   WHERE id=?""", (text, emotion, alpha, len(text.split()), edited, now, lid))
        log_event(f"Line {'reset to the script' if body.get('reset') else 'edited'}: “{text[:80]}”", source="review",
                  character=line["character"])
    return {"ok": True, "changed": changed, "spoken_text": text}


@app.get("/api/lines/{lid}/row", response_class=HTMLResponse)
def api_line_row(lid: str, who: int = 0):
    """The line as shown in lists, so the page can refresh one line in place."""
    line = attach_takes([line_or_404(lid)])[0]
    line["slug"] = q1("SELECT slug FROM characters WHERE name=?", (line["character"],))["slug"]
    return templates.env.get_template("_macros.html").module.line_row(line, show_character=bool(who))


def takes_changed():
    execute("INSERT OR REPLACE INTO meta VALUES ('takes_changed', ?)", (str(time.time()),))


def store_take(lid, data, meta):
    line = line_or_404(lid)
    c = q1("SELECT slug FROM characters WHERE name=?", (line["character"],))
    rel = os.path.join("takes", c["slug"], f"{lid}_{int(time.time() * 1000)}.wav")
    os.makedirs(os.path.join(db.DATA_DIR, os.path.dirname(rel)), exist_ok=True)
    with open(os.path.join(db.DATA_DIR, rel), "wb") as f:
        f.write(data)
    take_id = execute(
        """INSERT INTO takes(line_id, file, seed, emotion, emo_alpha, duration, asr_text, wer, similarity, created, spoken)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (lid, rel, meta.get("seed"), meta.get("emotion"), meta.get("emo_alpha"),
         meta.get("duration") or wav_duration(data), meta.get("asr_text"), meta.get("wer"), meta.get("similarity"),
         time.time(), meta.get("spoken") or line["spoken_text"]))
    execute("UPDATE lines SET current_take=?, status='generated', updated=? WHERE id=?", (take_id, time.time(), lid))
    return take_id


@app.post("/api/lines/{lid}/takes")
async def api_upload_take(lid: str, file: UploadFile = File(...), meta: str = Form("{}")):
    """Pipeline upload: WAV file + JSON meta (seed, emotion, emo_alpha, asr_text, wer, similarity)."""
    data = await file.read()
    take_id = store_take(lid, data, json.loads(meta or "{}"))
    line = line_or_404(lid)
    log_event(f"Take uploaded for line {lid}", source="pipeline", character=line["character"])
    return {"ok": True, "take_id": take_id}


def speak_for(c, text, emotion, alpha, seed):
    """One take of a line in a character's voice, with its sound effects."""
    pitch = 1.0
    if speech.SFX_TOKEN.search(text) and c["voice_name"]:
        with open(voice_audio(c["slug"]).path, "rb") as f:
            pitch = speech.pitch_factor(f.read())
    return speech.speak_line(tts.speak, c["voice_name"], speech.unabbreviate(text), emotion, alpha, seed, pitch)[0]


@app.post("/api/lines/{lid}/generate")
async def api_generate(lid: str, request: Request):
    """Generate a new take on the TTS server with the character's saved voice (new random seed by default)."""
    body = await request.json() if (await request.body()) else {}
    line = line_or_404(lid)
    c = q1("SELECT * FROM characters WHERE name=?", (line["character"],))
    if not c["voice_name"] and re.search(r"\w", speech.SFX_TOKEN.sub("", line["spoken_text"])):
        raise HTTPException(400, "this character has no voice yet; cast one first")
    seed = int(body.get("seed", random.randint(1, 2**31 - 1)))
    emotion = json.loads(line["emotion"]) if line["emotion"] else None
    log_event(f"Generating a take: “{line['spoken_text'][:80]}”", character=c["name"])
    try:
        data = await run_in_threadpool(speak_for, c, line["spoken_text"], emotion, line["emo_alpha"], seed)
    except Exception as e:
        log_event(f"Take generation failed: {e}", level="error", character=c["name"])
        raise HTTPException(502, f"TTS server: {e}")
    take_id = store_take(lid, data, dict(seed=seed, emotion=line["emotion"], emo_alpha=line["emo_alpha"],
                                    spoken=line["spoken_text"]))
    return {"ok": True, "take_id": take_id, "seed": seed}


@app.post("/api/lines/{lid}/current/{take_id}")
def api_set_current(lid: str, take_id: int):
    t = q1("SELECT * FROM takes WHERE id=? AND line_id=?", (take_id, lid))
    if not t:
        raise HTTPException(404)
    execute("UPDATE lines SET current_take=?, status='generated', updated=? WHERE id=?", (take_id, time.time(), lid))
    takes_changed()
    return {"ok": True}


@app.post("/api/characters/{slug}")
async def api_character_update(slug: str, request: Request):
    body = await request.json()
    character_or_404(slug)
    fields = {k: body[k] for k in ("description", "sample_text", "notes", "voice_name", "cast_status", "cast_by") if k in body}
    if "cast_by" in fields and fields["cast_by"] not in ("manual", "auto", None):
        raise HTTPException(400, "cast_by must be manual or auto")
    if "voice_name" in fields and fields["voice_name"] is not None and not VOICE_NAME_RE.fullmatch(fields["voice_name"]):
        raise HTTPException(400, "voice_name may only contain a-z, 0-9, '-' and '_'")
    if "cast_status" in fields and fields["cast_status"] not in ("uncast", "candidates", "cast"):
        raise HTTPException(400, "bad cast_status")
    if not fields:
        raise HTTPException(400, "nothing to update")
    sets = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE characters SET {sets} WHERE slug=?", (*fields.values(), slug))
    return {"ok": True}


@app.post("/api/characters/{slug}/design")
async def api_design(slug: str, request: Request):
    """Ask the TTS server for n candidate voices from the character's description."""
    body = await request.json() if (await request.body()) else {}
    c = character_or_404(slug)
    description = body.get("description") or c["description"]
    if not description:
        raise HTTPException(400, "write a voice description first")
    sample = body.get("sample_text") or c["sample_text"] or None
    n = max(1, min(6, int(body.get("n", 3))))
    seed = int(body.get("seed", random.randint(1, 2**31 - 1)))
    source = body.get("source", "studio")[:40]
    log_event(f"Designing {n} candidate voices", source=source, character=c["name"])
    t0 = time.time()
    try:
        cands = await run_in_threadpool(tts.design, description, sample, n, seed)
    except Exception as e:
        log_event(f"Voice design failed: {e}", level="error", source=source, character=c["name"])
        raise HTTPException(502, f"TTS server: {e}")
    log_event(f"{len(cands)} candidate voices ready ({time.time() - t0:.0f}s)", source=source, character=c["name"])
    os.makedirs(os.path.join(CAND_DIR, slug), exist_ok=True)
    ids = []
    for cand, wav in cands:
        rel = os.path.join("candidates", slug, f"{cand['candidate_id']}.wav")
        with open(os.path.join(db.DATA_DIR, rel), "wb") as f:
            f.write(wav)
        execute("""INSERT OR REPLACE INTO candidates(id, character, file, description, sample_text, seed, created)
                   VALUES (?,?,?,?,?,?,?)""",
                (cand["candidate_id"], c["name"], rel, cand.get("description"), cand.get("sample_text"),
                 cand.get("seed"), time.time()))
        ids.append(cand["candidate_id"])
    execute("UPDATE characters SET cast_status=CASE WHEN voice_name IS NULL THEN 'candidates' ELSE cast_status END "
            "WHERE slug=?", (slug,))
    return {"ok": True, "candidates": ids}


@app.post("/api/candidates/{cid}/choose")
async def api_choose(cid: str, request: Request):
    """Body (optional): {"by": "auto"} when a script picks the voice; the UI counts as manual."""
    body = await request.json() if (await request.body()) else {}
    by = "auto" if body.get("by") == "auto" else "manual"
    result = await run_in_threadpool(choose_candidate, cid, by)
    cand = q1("SELECT character FROM candidates WHERE id=?", (cid,))
    log_event(f"Voice chosen ({by}): candidate {cid}", source="auto-cast" if by == "auto" else "studio",
              character=cand["character"] if cand else None)
    return result


def choose_candidate(cid, by):
    cand = q1("SELECT * FROM candidates WHERE id=?", (cid,))
    if not cand:
        raise HTTPException(404)
    c = q1("SELECT * FROM characters WHERE name=?", (cand["character"],))
    voice_name = c["slug"]
    try:
        tts.save_voice(voice_name, cid, overwrite=True)
    except Exception as e:
        log_event(f"Saving voice failed: {e}", level="error", character=c["name"])
        raise HTTPException(502, f"TTS server: {e}")
    # Keep a local copy of the reference so the voice can always be restored with /v1/voices/upload.
    with open(os.path.join(db.DATA_DIR, cand["file"]), "rb") as src, \
            open(os.path.join(REF_DIR, f"{voice_name}.wav"), "wb") as dst:
        dst.write(src.read())
    execute("UPDATE candidates SET chosen=(id=?) WHERE character=?", (cid, cand["character"]))
    execute("UPDATE characters SET voice_name=?, cast_status='cast', cast_by=? WHERE slug=?", (voice_name, by, c["slug"]))
    return {"ok": True, "voice_name": voice_name, "cast_by": by}


@app.post("/api/candidates/{cid}/reject")
def api_reject_candidate(cid: str):
    execute("UPDATE candidates SET rejected=1 WHERE id=?", (cid,))
    return {"ok": True}


# ---------------------------------------------------------------- live: jobs + activity log

STALE_AFTER = 600  # a running job that has not reported for 10 minutes is shown as stalled


def job_view(j):
    j = dict(j)
    now = time.time()
    j["stalled"] = j["status"] == "running" and now - (j["updated"] or 0) > STALE_AFTER
    elapsed = (j["finished"] or now) - (j["started"] or now)
    j["elapsed"] = elapsed
    j["eta"] = None
    if j["status"] == "running" and j["done"] and j["total"] and j["done"] < j["total"]:
        j["eta"] = elapsed / j["done"] * (j["total"] - j["done"])
    return j


@app.post("/api/jobs")
async def api_job_create(request: Request):
    """Background scripts register a job: {name, total, source?}. Returns {id}."""
    body = await request.json()
    now = time.time()
    jid = execute("INSERT INTO jobs(name, total, started, updated) VALUES (?,?,?,?)",
                  (str(body.get("name", "job"))[:120], int(body.get("total", 0)), now, now))
    log_event(f"Job started: {body.get('name')} ({body.get('total', 0)} items)", source=body.get("source", "job"),
              job_id=jid)
    return {"id": jid}


@app.post("/api/jobs/{jid}")
async def api_job_update(jid: int, request: Request):
    """Progress: {done?, total?, current?, message?, status?: running|finished|failed|stopped}."""
    body = await request.json()
    job = q1("SELECT * FROM jobs WHERE id=?", (jid,))
    if not job:
        raise HTTPException(404, "no such job")
    status = body.get("status", job["status"])
    if status not in ("running", "finished", "failed", "stopped"):
        raise HTTPException(400, "bad status")
    now = time.time()
    execute("""UPDATE jobs SET done=?, total=?, current=?, message=?, status=?, updated=?,
               finished=CASE WHEN ? != 'running' THEN ? ELSE finished END WHERE id=?""",
            (int(body.get("done", job["done"])), int(body.get("total", job["total"])),
             str(body.get("current", job["current"]))[:200], str(body.get("message", job["message"]))[:500],
             status, now, status, now, jid))
    if status != job["status"] and status != "running":
        log_event(f"Job {status}: {job['name']} {body.get('message', '')}".strip(),
                  level="error" if status == "failed" else "info", source="job", job_id=jid)
    return {"ok": True}


@app.get("/api/jobs")
def api_jobs(active: int = 0, limit: int = 20):
    if active:
        rows = q("SELECT * FROM jobs WHERE status='running' ORDER BY id DESC")
    else:
        rows = q("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (min(limit, 200),))
    return [job_view(j) for j in rows]


@app.post("/api/events")
async def api_event_post(request: Request):
    """Background scripts log a line: {message, level?, source?, character?, job_id?}."""
    body = await request.json()
    if not body.get("message"):
        raise HTTPException(400, "message required")
    log_event(str(body["message"]), body.get("level", "info"), str(body.get("source", "script")),
              body.get("character"), body.get("job_id"))
    return {"ok": True}


@app.get("/api/events")
def api_events(after: int = 0, limit: int = 200, level: str = "", source: str = ""):
    where, args = ["id > ?"], [after]
    if level == "warn":
        where.append("level IN ('warn','error')")
    elif level == "error":
        where.append("level='error'")
    if source:
        where.append("source=?"); args.append(source)
    rows = q(f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", args + [min(limit, 1000)])
    slugs = {r["name"]: r["slug"] for r in q("SELECT name, slug FROM characters")}
    for r in rows:
        r["slug"] = slugs.get(r["character"])
    return rows


# ---------------------------------------------------------------- downloadable mod build

RELEASE_DIR = os.path.join(db.DATA_DIR, "release")
RELEASE_MOD = os.path.join(RELEASE_DIR, release.MOD_NAME)
RELEASE_ZIP = os.path.join(RELEASE_DIR, release.MOD_NAME + ".zip")
RELEASE_INFO = os.path.join(RELEASE_DIR, "release.json")
_release_lock = threading.Lock()
_release_state = {"building": False, "error": None, "progress": ""}


def release_info():
    info = json.load(open(RELEASE_INFO, encoding="utf-8")) if os.path.exists(RELEASE_INFO) else None
    latest = (q1("SELECT COALESCE(MAX(created), 0) AS t FROM takes") or {}).get("t", 0)
    latest = max(latest, float((q1("SELECT value FROM meta WHERE key='takes_changed'") or {}).get("value") or 0))
    ready = q1("SELECT COUNT(*) AS n FROM lines WHERE active=1 AND status IN ('generated','approved')")["n"]
    total = q1("SELECT COUNT(*) AS n FROM lines WHERE active=1")["n"]
    return dict(build=info, available=bool(info and os.path.exists(RELEASE_ZIP)),
                stale=bool(info) and latest > info.get("built", 0), recordings_ready=ready, recordings_total=total,
                **_release_state)


def _build_release(reason):
    jid = execute("INSERT INTO jobs(name, total, started, updated) VALUES (?,?,?,?)",
                  ("Build downloadable mod zip", 0, time.time(), time.time()))
    log_event(f"Building the mod zip ({reason})", source="release", job_id=jid)
    try:
        os.makedirs(RELEASE_DIR, exist_ok=True)

        def progress(done, total):
            _release_state["progress"] = f"encoding {done}/{total}"
            execute("UPDATE jobs SET done=?, total=?, current='encoding', updated=? WHERE id=?",
                    (done, total, time.time(), jid))

        summary = release.export(db.DATA_DIR, RELEASE_MOD, progress=progress)
        _release_state["progress"] = "zipping"
        summary["zip_bytes"] = release.make_zip(RELEASE_MOD, RELEASE_ZIP)
        with open(RELEASE_INFO, "w", encoding="utf-8") as f:
            json.dump(summary, f)
        msg = f"{summary['files']} voice files, {summary['characters']} characters, {summary['zip_bytes'] / 1e6:.0f} MB"
        execute("UPDATE jobs SET status='finished', message=?, finished=?, updated=? WHERE id=?",
                (msg, time.time(), time.time(), jid))
        log_event(f"Mod zip ready: {msg}", source="release", job_id=jid)
        _release_state["error"] = None
    except Exception as e:  # keep the previous zip; show the error on the page
        _release_state["error"] = str(e)[:300]
        execute("UPDATE jobs SET status='failed', message=?, finished=?, updated=? WHERE id=?",
                (str(e)[:500], time.time(), time.time(), jid))
        log_event(f"Mod zip build failed: {e}", level="error", source="release", job_id=jid)
    finally:
        _release_state["building"] = False
        _release_state["progress"] = ""
        _release_lock.release()


def start_release_build(reason="requested"):
    if not _release_lock.acquire(blocking=False):
        return False
    _release_state["building"] = True
    threading.Thread(target=_build_release, args=(reason,), daemon=True).start()
    return True


@app.get("/download", response_class=HTMLResponse)
def download_page(request: Request):
    return templates.TemplateResponse(request, "download.html", dict(info=release_info()))


@app.get("/api/release")
def api_release():
    return release_info()


@app.post("/api/release/build")
def api_release_build():
    started = start_release_build("requested from the download page")
    return {"started": started, **release_info()}


@app.get("/download/FF9AIVoice.zip")
def download_zip():
    info = release_info()
    if not info["available"]:
        raise HTTPException(404, "no build yet; start one on the download page")
    b = info["build"]
    stamp = time.strftime("%Y%m%d-%H%M", time.gmtime(b["built"]))
    return FileResponse(RELEASE_ZIP, media_type="application/zip",
                        filename=f"{release.MOD_NAME}-{stamp}-{b['files']}files.zip")


@app.get("/live", response_class=HTMLResponse)
def live(request: Request):
    sources = [r["source"] for r in q("SELECT DISTINCT source FROM events ORDER BY source")]
    return templates.TemplateResponse(request, "live.html", dict(sources=sources))


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if request.url.path.startswith(("/api/", "/audio/")):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
    return HTMLResponse(f"<h1>{exc.status_code}</h1><p>{exc.detail}</p><p><a href='/'>Back</a></p>",
                        status_code=exc.status_code, headers=exc.headers)
