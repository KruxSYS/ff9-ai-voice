"""SQLite store for the voice studio: characters, recordings (unique lines), targets, takes, candidates."""
import os
import sqlite3
import threading

DATA_DIR = os.environ.get("STUDIO_DATA", "/data/store")
DB_PATH = os.path.join(DATA_DIR, "studio.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS characters (
    slug TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    tier TEXT NOT NULL,              -- party | major | supporting | bit
    shown_as TEXT DEFAULT '',
    battle_only INTEGER DEFAULT 0,
    voice_name TEXT,                 -- saved voice on the TTS server
    description TEXT DEFAULT '',     -- voice design description (casting bible)
    sample_text TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    cast_status TEXT DEFAULT 'uncast',  -- uncast | candidates | cast
    cast_by TEXT,                    -- manual | auto (who picked the voice)
    active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS lines (
    id TEXT PRIMARY KEY,             -- stable hash of (character, text)
    character TEXT NOT NULL,
    text TEXT NOT NULL,              -- as shown in game
    spoken_text TEXT NOT NULL,       -- what the voice says (rewording / normalisation)
    kind TEXT NOT NULL,
    source TEXT DEFAULT '',          -- how the speaker was identified
    speakers TEXT DEFAULT '',        -- speaker names as shown in game
    order_key INTEGER DEFAULT 0,
    occurrences INTEGER DEFAULT 1,
    words INTEGER DEFAULT 0,
    emotion TEXT,                    -- JSON dict for IndexTTS2
    emo_alpha REAL,
    status TEXT DEFAULT 'pending',   -- pending | generated | approved | rejected
    note TEXT DEFAULT '',
    current_take INTEGER,
    active INTEGER DEFAULT 1,
    updated REAL
);
CREATE INDEX IF NOT EXISTS lines_char ON lines(character, order_key);
CREATE INDEX IF NOT EXISTS lines_status ON lines(status);
CREATE TABLE IF NOT EXISTS targets (
    voice_path TEXT PRIMARY KEY,     -- Memoria path without extension
    line_id TEXT NOT NULL,
    zone TEXT, msg INTEGER, page TEXT, kind TEXT
);
CREATE INDEX IF NOT EXISTS targets_line ON targets(line_id);
CREATE INDEX IF NOT EXISTS targets_zone ON targets(zone, msg);
CREATE TABLE IF NOT EXISTS takes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    line_id TEXT NOT NULL,
    file TEXT NOT NULL,
    seed INTEGER, emotion TEXT, emo_alpha REAL,
    duration REAL, asr_text TEXT, wer REAL, similarity REAL,
    created REAL
);
CREATE INDEX IF NOT EXISTS takes_line ON takes(line_id);
CREATE TABLE IF NOT EXISTS candidates (
    id TEXT PRIMARY KEY,             -- TTS server candidate id
    character TEXT NOT NULL,
    file TEXT NOT NULL,
    description TEXT, sample_text TEXT, seed INTEGER,
    chosen INTEGER DEFAULT 0,
    rejected INTEGER DEFAULT 0,
    created REAL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    status TEXT DEFAULT 'running',   -- running | finished | failed | stopped
    total INTEGER DEFAULT 0,
    done INTEGER DEFAULT 0,
    current TEXT DEFAULT '',
    message TEXT DEFAULT '',
    started REAL, updated REAL, finished REAL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    source TEXT DEFAULT 'studio',
    level TEXT DEFAULT 'info',       -- info | warn | error
    message TEXT NOT NULL,
    character TEXT,
    job_id INTEGER
);
"""

_init_lock = threading.Lock()


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    with _init_lock:
        con = connect()
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute("PRAGMA table_info(characters)")}
        if "cast_by" not in cols:  # migration for databases created before cast_by existed
            con.execute("ALTER TABLE characters ADD COLUMN cast_by TEXT")
            con.execute("UPDATE characters SET cast_by='manual' WHERE voice_name IS NOT NULL")
        cols = {r[1] for r in con.execute("PRAGMA table_info(lines)")}
        if "edited" not in cols:  # manual edits from the web UI
            con.execute("ALTER TABLE lines ADD COLUMN edited INTEGER DEFAULT 0")   # 1: keep the edit on re-import
            con.execute("ALTER TABLE lines ADD COLUMN script_text TEXT")           # what the script says (for undo)
            con.execute("ALTER TABLE lines ADD COLUMN script_emotion TEXT")
            con.execute("ALTER TABLE lines ADD COLUMN script_alpha REAL")
            con.execute("UPDATE lines SET edited=0, script_text=spoken_text, script_emotion=emotion, script_alpha=emo_alpha")
        if "spoken" not in {r[1] for r in con.execute("PRAGMA table_info(takes)")}:
            # The words each take was made with: tells when a line was changed after its take.
            con.execute("ALTER TABLE takes ADD COLUMN spoken TEXT")
            con.execute("""UPDATE takes SET (spoken, emotion, emo_alpha) = (SELECT spoken_text, emotion, emo_alpha FROM lines
                           WHERE current_take=takes.id) WHERE id IN (SELECT current_take FROM lines)""")
        con.commit()
        con.close()
