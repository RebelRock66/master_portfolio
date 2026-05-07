"""Layer 4 — Storage + Retrieval: SQLite index with FTS5 full-text search."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import config
from .extraction import VideoData
from .transformation import safe_filename, to_markdown


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    video_id      TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    channel       TEXT NOT NULL,
    url           TEXT NOT NULL,
    upload_date   TEXT,
    duration_sec  INTEGER,
    description   TEXT,
    tags          TEXT,     -- JSON array
    md_path       TEXT NOT NULL,
    ingested_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Contentless FTS5 table for keyword search across all text fields.
-- porter tokeniser enables basic stemming (search, searched, searching → same stem).
CREATE VIRTUAL TABLE IF NOT EXISTS videos_fts USING fts5(
    video_id  UNINDEXED,
    title,
    channel,
    description,
    transcript,
    tokenize='porter unicode61'
);
"""


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def init_db(db_path: Path = config.DB_PATH) -> None:
    """Create tables if they don't exist yet."""
    with _connect(db_path) as conn:
        conn.executescript(_SCHEMA)


def is_ingested(video_id: str, db_path: Path = config.DB_PATH) -> bool:
    """Return True if this video_id is already in the database."""
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM videos WHERE video_id = ?", (video_id,)
        ).fetchone()
    return row is not None


def store(
    video: VideoData,
    db_path: Path = config.DB_PATH,
    vault_dir: Path = config.VAULT_DIR,
) -> Path:
    """Write the .md file and upsert the database + FTS index.

    Idempotent: re-running on the same video_id overwrites the previous record
    and refreshes the FTS entry rather than duplicating it.
    Returns the path of the written .md file.
    """
    vault_dir.mkdir(parents=True, exist_ok=True)

    md_content = to_markdown(video)
    filename = safe_filename(video.title, video.video_id)
    md_path = vault_dir / filename
    md_path.write_text(md_content, encoding="utf-8")

    transcript_text = " ".join(seg.text for seg in video.transcript)

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO videos
                (video_id, title, channel, url, upload_date,
                 duration_sec, description, tags, md_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                title        = excluded.title,
                channel      = excluded.channel,
                upload_date  = excluded.upload_date,
                duration_sec = excluded.duration_sec,
                description  = excluded.description,
                tags         = excluded.tags,
                md_path      = excluded.md_path
            """,
            (
                video.video_id,
                video.title,
                video.channel,
                video.url,
                video.upload_date,
                video.duration,
                video.description,
                json.dumps(video.tags),
                str(md_path),
            ),
        )

        # Replace the FTS entry so a re-ingest doesn't create duplicate rows.
        conn.execute(
            "DELETE FROM videos_fts WHERE video_id = ?", (video.video_id,)
        )
        conn.execute(
            """
            INSERT INTO videos_fts (video_id, title, channel, description, transcript)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                video.video_id,
                video.title,
                video.channel,
                video.description,
                transcript_text,
            ),
        )

    return md_path


def search(
    query: str,
    limit: int = 10,
    db_path: Path = config.DB_PATH,
) -> list[dict]:
    """Full-text search across title, channel, description, and transcript.

    Results are ranked by FTS5's built-in BM25 ranking (lower rank = better).
    """
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT v.video_id, v.title, v.channel, v.upload_date,
                   v.duration_sec, v.url, v.md_path,
                   fts.rank
            FROM   videos_fts AS fts
            JOIN   videos     AS v USING (video_id)
            WHERE  videos_fts MATCH ?
            ORDER  BY fts.rank
            LIMIT  ?
            """,
            (query, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def list_videos(
    limit: int = 50,
    db_path: Path = config.DB_PATH,
) -> list[dict]:
    """Return the most-recently ingested videos."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT video_id, title, channel, upload_date, duration_sec, md_path
            FROM   videos
            ORDER  BY ingested_at DESC
            LIMIT  ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
