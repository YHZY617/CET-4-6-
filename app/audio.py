"""Local listening audio. Files stay under the data directory and are never uploaded."""

from __future__ import annotations

import re
from pathlib import Path

from app.db import connect
from app.parser import new_id
from app.paths import data_dir

MAX_AUDIO = 80_000_000
AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".aac": "audio/aac",
}


def save_audio(paper_id: str, filename: str, data: bytes) -> dict[str, str]:
    from app.store import get_paper_row, now

    if get_paper_row(paper_id) is None:
        raise KeyError(paper_id)
    if len(data) > MAX_AUDIO:
        raise ValueError("音频超过 80MB。")
    if not data:
        raise ValueError("音频是空的。")
    suffix = Path(filename or "").suffix.lower()
    mime = AUDIO_TYPES.get(suffix)
    if mime is None:
        raise ValueError("请选择 mp3、m4a、wav、ogg 或 aac。")
    audio_id = new_id()
    stored = f"{audio_id}{suffix}"
    folder = _folder(paper_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / stored
    target.write_bytes(data)
    stamp = now()
    safe_name = Path(filename).name or stored
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO paper_audio (id, paper_id, filename, stored_name, mime, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (audio_id, paper_id, safe_name[:200], stored, mime, stamp),
        )
    return {"id": audio_id, "filename": safe_name[:200], "mime": mime, "created_at": stamp}


def list_audio(paper_id: str) -> list[dict[str, str]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, filename, mime, created_at FROM paper_audio WHERE paper_id = ? ORDER BY created_at",
            (paper_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def audio_file(paper_id: str, audio_id: str) -> tuple[Path, str, str]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,40}", audio_id or ""):
        raise KeyError(audio_id)
    with connect() as conn:
        row = conn.execute(
            "SELECT filename, stored_name, mime FROM paper_audio WHERE id = ? AND paper_id = ?",
            (audio_id, paper_id),
        ).fetchone()
    if row is None:
        raise KeyError(audio_id)
    folder = _folder(paper_id).resolve()
    path = (folder / row["stored_name"]).resolve()
    if folder != path.parent:
        raise KeyError(audio_id)
    if not path.is_file():
        raise KeyError(audio_id)
    return path, row["mime"], row["filename"]


def delete_audio(paper_id: str, audio_id: str) -> bool:
    try:
        path, _mime, _name = audio_file(paper_id, audio_id)
    except KeyError:
        return False
    path.unlink(missing_ok=True)
    with connect() as conn:
        conn.execute("DELETE FROM paper_audio WHERE id = ? AND paper_id = ?", (audio_id, paper_id))
    return True


def discard_paper_audio(paper_id: str) -> None:
    folder = _folder(paper_id)
    if folder.exists():
        for child in folder.iterdir():
            if child.is_file():
                child.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass
    with connect() as conn:
        conn.execute("DELETE FROM paper_audio WHERE paper_id = ?", (paper_id,))


def _folder(paper_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", paper_id) or "paper"
    return data_dir() / "audio" / safe
