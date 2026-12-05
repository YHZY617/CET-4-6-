"""SQLite helpers. One local file, so a browser refresh keeps the wrong-question notebook."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.paths import data_dir

_lock = threading.Lock()


def db_path() -> Path:
    return data_dir() / "cet.db"


def init_db() -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS papers (
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              level TEXT NOT NULL,
              source_name TEXT,
              source_hash TEXT,
              raw_text TEXT,
              doc_json TEXT NOT NULL,
              summary_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_papers_hash
              ON papers(source_hash)
              WHERE source_hash IS NOT NULL AND source_hash != '';

            CREATE TABLE IF NOT EXISTS attempts (
              id TEXT PRIMARY KEY,
              paper_id TEXT,
              mode TEXT,
              title TEXT,
              created_at TEXT NOT NULL,
              correct INTEGER,
              total INTEGER,
              ungraded INTEGER,
              detail_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS wrong_items (
              id TEXT PRIMARY KEY,
              question_id TEXT,
              paper_id TEXT,
              paper_title TEXT,
              level TEXT,
              section_kind TEXT,
              section_title TEXT,
              number TEXT,
              qtype TEXT,
              passage TEXT,
              script TEXT,
              directions TEXT,
              stem TEXT,
              options_json TEXT,
              choices_json TEXT,
              answer TEXT,
              explanation TEXT,
              user_answer TEXT,
              wrong_count INTEGER NOT NULL DEFAULT 1,
              mastered INTEGER NOT NULL DEFAULT 0,
              last_result TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_wrong_qid ON wrong_items(question_id);

            CREATE TABLE IF NOT EXISTS unparsed (
              id TEXT PRIMARY KEY,
              source_name TEXT,
              source_hash TEXT,
              reason TEXT,
              raw_text TEXT,
              created_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unparsed_hash
              ON unparsed(source_hash)
              WHERE source_hash IS NOT NULL AND source_hash != '';

            CREATE TABLE IF NOT EXISTS vocab (
              word TEXT PRIMARY KEY,
              display TEXT,
              count INTEGER,
              doc_freq INTEGER,
              rank INTEGER,
              definition TEXT,
              collocations TEXT
            );

            CREATE TABLE IF NOT EXISTS meta (
              key TEXT PRIMARY KEY,
              value TEXT
            );

            CREATE TABLE IF NOT EXISTS section_progress (
              paper_id TEXT NOT NULL,
              section_id TEXT NOT NULL,
              answers_json TEXT NOT NULL,
              submitted INTEGER NOT NULL DEFAULT 0,
              attempt_id TEXT,
              updated_at TEXT NOT NULL,
              PRIMARY KEY (paper_id, section_id)
            );

            CREATE TABLE IF NOT EXISTS paper_audio (
              id TEXT PRIMARY KEY,
              paper_id TEXT NOT NULL,
              filename TEXT NOT NULL,
              stored_name TEXT NOT NULL,
              mime TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_paper_audio_paper ON paper_audio(paper_id);
            """
        )


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    data_dir().mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(db_path(), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
