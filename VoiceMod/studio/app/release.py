"""Build the Memoria voice mod from the studio's current takes (folder + downloadable zip).

Standalone (stdlib + ffmpeg): used by the studio's download page and by VoiceMod/tools/export_mod.py.

Mod layout: <out>/StreamingAssets/Assets/Resources/Sounds/Voices/us/<zone>/va_<msg>[_P<page>].ogg
(Memoria's AssetManager looks there for sound assets of every folder listed in Memoria.ini [Mod] FolderNames).
One recording can serve several voice paths (the same words said in several places); each path gets its own
copy because Memoria looks files up by path. Files whose take did not change are kept (incremental).
"""
import json
import os
import shutil
import sqlite3
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

MOD_NAME = "FF9AIVoice"
SOUNDS = "StreamingAssets/Assets/Resources/Sounds"
README = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mod_readme.txt")
LAUNCHER_FILES = ("ModDescription.xml", "Preset.ini", "mod_preview.jpg")
BATTLE_VOICES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mod_battle_voices.txt")
CREDITS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mod_credits.txt")


def encode(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".tmp.ogg"
    # Light polish: trim leading/trailing silence, normalise loudness so every voice sits at the same level.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
                    "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,"
                    "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse,"
                    "loudnorm=I=-18:TP=-1.5:LRA=11",
                    "-ar", "44100", "-ac", "1", "-c:a", "libvorbis", "-q:a", "5", tmp], check=True)
    os.replace(tmp, dst)


def latest_take_time(data):
    con = sqlite3.connect(f"file:{data}/studio.db?mode=ro", uri=True)
    try:
        return con.execute("SELECT COALESCE(MAX(created), 0) FROM takes").fetchone()[0]
    finally:
        con.close()


def export(data, out, approved=False, scenes=None, progress=None):
    """Write/refresh the mod folder. Returns a summary dict."""
    con = sqlite3.connect(f"file:{data}/studio.db?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    status = "('approved')" if approved else "('generated','approved')"
    rows = con.execute(f"""SELECT t.voice_path, t.zone, t.kind, l.character, l.spoken_text, k.id AS take, k.file
                           FROM targets t JOIN lines l ON l.id=t.line_id AND l.active=1
                           JOIN takes k ON k.id=l.current_take
                           WHERE l.status IN {status}""").fetchall()
    con.close()
    if scenes:
        rows = [r for r in rows if ("b" if r["kind"] == "battle" else "z") + r["zone"] in scenes]
    manifest_path = os.path.join(out, "voice_manifest.json")
    old = json.load(open(manifest_path, encoding="utf-8")) if os.path.exists(manifest_path) else {}
    jobs, manifest = [], {}
    for r in rows:
        path = "Voices/" + r["voice_path"].split("/", 1)[1]
        if r["kind"] == "battle":
            path = path.lower()                           # VoicePlayer lowercases battle paths
        dst = os.path.join(out, SOUNDS, path + ".ogg")
        # No script text in the public pack: the game's dialogue belongs to Square Enix.
        manifest[path] = dict(take=r["take"], character=r["character"])
        if old.get(path, {}).get("take") != r["take"] or not os.path.exists(dst):
            jobs.append((os.path.join(data, r["file"]), dst))
    done = 0
    with ThreadPoolExecutor(os.cpu_count() or 4) as ex:
        for _ in ex.map(lambda j: encode(*j), jobs):
            done += 1
            if progress and done % 50 == 0:
                progress(done, len(jobs))
    removed = set(old) - set(manifest)
    for path in removed:                                  # line rejected / take removed since last export
        f = os.path.join(out, SOUNDS, path + ".ogg")
        if os.path.exists(f):
            os.remove(f)
    os.makedirs(out, exist_ok=True)
    zones = sorted({p.split("/")[2] for p in manifest}, key=lambda z: (not z.isdigit(), int(z) if z.isdigit() else 0))
    chars = sorted({v["character"] for v in manifest.values()})
    summary = dict(files=len(manifest), encoded=len(jobs), removed=len(removed), characters=len(chars),
                   zones=zones, approved_only=approved, built=time.time())
    build = (f"{summary['files']} voice files, {len(chars)} characters, "
             f"{'approved lines only' if approved else 'all generated lines'}, built "
             f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(summary['built']))}")
    with open(README, encoding="utf-8") as f, open(os.path.join(out, "README.txt"), "w", encoding="utf-8") as g:
        g.write(f.read().replace("VERSION_PLACEHOLDER", build).replace("\r\n", "\n").replace("\n", "\r\n"))
    for name in LAUNCHER_FILES:                             # what Memoria's mod manager shows, and offers to switch on
        shutil.copyfile(os.path.join(os.path.dirname(README), name), os.path.join(out, name))
    # When to play the battle shouts; Memoria looks for this file in the mod's root folder.
    with open(BATTLE_VOICES, encoding="utf-8") as f, \
            open(os.path.join(out, "BattleVoiceEffects.txt"), "w", encoding="utf-8", newline="\r\n") as g:
        g.write(f.read())
    with open(CREDITS, encoding="utf-8") as f, open(os.path.join(out, "CREDITS.txt"), "w", encoding="utf-8") as g:
        g.write(f.read().replace("\r\n", "\n").replace("\n", "\r\n"))
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=0, sort_keys=True)
    return summary


def make_zip(mod_dir, zip_path):
    """Zip the mod folder with FF9AIVoice/ as the top folder (Ogg is already compressed: store it)."""
    tmp = zip_path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for root, _, files in os.walk(mod_dir):
            for fn in sorted(files):
                full = os.path.join(root, fn)
                arc = os.path.join(MOD_NAME, os.path.relpath(full, mod_dir))
                z.write(full, arc, compress_type=zipfile.ZIP_DEFLATED if fn.endswith((".txt", ".json")) else None)
    os.replace(tmp, zip_path)
    return os.path.getsize(zip_path)
