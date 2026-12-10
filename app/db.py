"""ReelForge — SQLite storage.

All state lives in data/reelforge.db. Every credit/money mutation goes
through credits.apply_delta() inside ONE transaction (ledger row + balance
update together, never two steps). File writes elsewhere use temp file +
os.replace (see jobs.py / server.py).
"""

import sqlite3
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
CLIPS_DIR = DATA_DIR / "clips"
THUMBS_DIR = DATA_DIR / "thumbs"
SCENES_DIR = DATA_DIR / "scenes"
GIFS_DIR = DATA_DIR / "gifs"
DB_PATH = DATA_DIR / "reelforge.db"

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    credits_balance INTEGER NOT NULL DEFAULT 0,
    last_daily_grant TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    delta INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    reason TEXT NOT NULL,
    ref_id TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    amount INTEGER NOT NULL,
    contact TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL DEFAULT 'upload',
    file_path TEXT NOT NULL,
    width INTEGER,
    height INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingredients (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'character'
        CHECK (kind IN ('character', 'object', 'scene', 'style')),
    description TEXT NOT NULL DEFAULT '',
    image_path TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    prompt TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'text'
        CHECK (mode IN ('text', 'frames', 'ingredients')),
    aspect TEXT NOT NULL DEFAULT '16:9'
        CHECK (aspect IN ('16:9', '9:16')),
    seconds INTEGER NOT NULL DEFAULT 8 CHECK (seconds IN (4, 8)),
    outputs INTEGER NOT NULL DEFAULT 1 CHECK (outputs BETWEEN 1 AND 4),
    cost INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'generating', 'done', 'pool_busy',
                          'failed')),
    error TEXT,
    clip_ids TEXT NOT NULL DEFAULT '[]',
    start_image_id TEXT,
    end_image_id TEXT,
    ingredient_ids TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    job_id TEXT REFERENCES jobs(id),
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'text',
    aspect TEXT NOT NULL DEFAULT '16:9',
    seconds INTEGER NOT NULL DEFAULT 8,
    cost INTEGER NOT NULL DEFAULT 0,
    file_path TEXT NOT NULL,
    thumb_path TEXT,
    favorite INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clip_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clip_id TEXT NOT NULL REFERENCES clips(id),
    version INTEGER NOT NULL,
    prompt TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scenes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    clip_ids TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'generating', 'done', 'failed')),
    error TEXT,
    file_path TEXT,
    duration REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    """One connection per call (sqlite3 is not shared across threads)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    for d in (UPLOADS_DIR, CLIPS_DIR, THUMBS_DIR, SCENES_DIR, GIFS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = connect()
        try:
            conn.executescript(SCHEMA)
            # Migration: clips.deleted_at (bin retention, added after v3.0)
            try:
                conn.execute("ALTER TABLE clips ADD COLUMN deleted_at TEXT")
            except sqlite3.OperationalError:
                pass  # already present
            conn.commit()
        finally:
            conn.close()


def row_to_dict(row):
    return dict(row) if row is not None else None
