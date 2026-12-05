"""Local study server. No accounts and no timer. Audio stays on this machine."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.annotate import annotate_many
from app.audio import MAX_AUDIO, audio_file, delete_audio, list_audio, save_audio
from app.db import init_db
from app.extract import extract_bytes
from app.parser import parse_document
from app.paths import seed_dir, vocab_dir
from app.seed import collect, ingest_files, promote_unparsed, scan
from app.store import (
    delete_paper,
    delete_unparsed,
    delete_wrong,
    get_attempt,
    get_paper_row,
    get_unparsed,
    list_papers,
    list_unparsed,
    list_wrong,
    model_answer,
    paper_document,
    save_paper,
    reopen_group,
    save_section_answers,
    set_mastered,
    submit_group,
    submit_paper,
    submit_section,
    submit_wrong,
    wrong_session,
)
from app.vocab import INDEX, ensure_loaded, merge_bytes, restore_default

logger = logging.getLogger("cet")
STATIC = Path(__file__).resolve().parents[1] / "static"
MAX_FILE = 30_000_000


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_dir().mkdir(parents=True, exist_ok=True)
    vocab_dir().mkdir(parents=True, exist_ok=True)
    ensure_loaded()
    if os.environ.get("CET_AUTOSCAN", "1") == "1":
        report = scan()
        if report["added"] or report["failed"] or report["vocab"]:
            logger.info(
                "资料扫描：新试卷 %s 份，未能拆题 %s 份。",
                len(report["added"]),
                len(report["failed"]),
            )
    yield


app = FastAPI(title="四六级练习", lifespan=lifespan, docs_url=None, redoc_url=None)


class PaperBody(BaseModel):
    paper: dict[str, Any]
    raw_text: str = ""
    source_name: str = ""


class AnswerBody(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)


class MasterBody(BaseModel):
    mastered: bool = True


class SessionBody(BaseModel):
    ids: list[str] = Field(default_factory=list)
    all_open: bool = False


class AnnotateBody(BaseModel):
    texts: dict[str, str] = Field(default_factory=dict)
    include_common: bool = False


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"ok": "true"}


@app.get("/api/home")
def home() -> dict[str, Any]:
    return {
        "papers": list_papers(),
        "unparsed": list_unparsed(),
        "vocab": INDEX.status(),
        "seed_dir": str(seed_dir().resolve()),
    }


@app.get("/api/vocab/status")
def vocab_status() -> dict[str, Any]:
    return INDEX.status()


@app.get("/api/vocab/lookup")
def vocab_lookup(q: str = "") -> dict[str, Any]:
    return {"items": INDEX.search(q)}


@app.post("/api/vocab/upload")
async def vocab_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    data = await _read_upload(file)
    try:
        merged = merge_bytes(file.filename or "vocab.csv", data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return INDEX.status() | merged


@app.post("/api/vocab/restore")
def vocab_restore() -> dict[str, Any]:
    try:
        restore_default()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return INDEX.status()


@app.post("/api/annotate")
def annotate(body: AnnotateBody) -> dict[str, Any]:
    return {"texts": annotate_many(body.texts, body.include_common)}


@app.post("/api/import")
async def import_file(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = file.filename or "upload"
    data = await _read_upload(file)
    suffix = Path(filename).suffix.lower()
    if suffix == ".zip":
        target = data_dir_upload(filename, data)
        return {"batch": True, **ingest_files(collect(target))}
    if suffix in {".csv", ".xlsx", ".xls"}:
        try:
            merged = merge_bytes(filename, data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"vocab": True, "source": "custom", **merged}
    try:
        text = extract_bytes(filename, data)
    except ValueError as exc:
        return {
            "batch": False,
            "extracted": False,
            "error": str(exc),
            "raw_text": "",
            "paper": None,
            "source_name": filename,
        }
    doc = parse_document(text, filename)
    raw_text = doc.pop("raw_text", text)
    return {
        "batch": False,
        "extracted": True,
        "error": doc.get("error"),
        "raw_text": raw_text,
        "paper": doc,
        "source_name": filename,
    }


@app.post("/api/scan")
def scan_materials() -> dict[str, Any]:
    return {"batch": True, **scan()}


@app.get("/api/papers")
def papers() -> dict[str, Any]:
    return {"papers": list_papers()}


@app.post("/api/papers")
def create_paper(body: PaperBody) -> dict[str, Any]:
    try:
        return save_paper(body.paper, body.raw_text, body.source_name, None)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/papers/{paper_id}")
def read_paper(paper_id: str, mode: str = "practice") -> dict[str, Any]:
    row = get_paper_row(paper_id)
    if row is None:
        raise HTTPException(404, "没有找到这份练习卷。")
    if mode not in {"practice", "edit"}:
        mode = "practice"
    return paper_document(row, mode)


@app.put("/api/papers/{paper_id}")
def update_paper(paper_id: str, body: PaperBody) -> dict[str, Any]:
    try:
        return save_paper(body.paper, body.raw_text, body.source_name, None, paper_id)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这份练习卷。") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/papers/{paper_id}")
def remove_paper(paper_id: str) -> dict[str, bool]:
    if not delete_paper(paper_id):
        raise HTTPException(404, "没有找到这份练习卷。")
    return {"ok": True}


@app.post("/api/papers/{paper_id}/reparse")
def reparse_paper(paper_id: str) -> dict[str, Any]:
    row = get_paper_row(paper_id)
    if row is None:
        raise HTTPException(404, "没有找到这份练习卷。")
    raw = row["raw_text"] or ""
    if not raw.strip():
        raise HTTPException(400, "没有留下原文，没法重新解析。")
    doc = parse_document(raw, row["source_name"] or "")
    doc.pop("raw_text", None)
    return {"paper": doc, "raw_text": raw, "source_name": row["source_name"] or "", "error": doc.get("error")}


@app.put("/api/papers/{paper_id}/sections/{section_id}")
def save_section(paper_id: str, section_id: str, body: AnswerBody) -> dict[str, Any]:
    try:
        return save_section_answers(paper_id, section_id, body.answers)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这一部分。") from exc


@app.post("/api/papers/{paper_id}/sections/{section_id}/submit")
def submit_one_section(paper_id: str, section_id: str, body: AnswerBody) -> dict[str, Any]:
    try:
        return submit_section(paper_id, section_id, body.answers)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这一部分。") from exc


@app.post("/api/papers/{paper_id}/groups/{group}/submit")
def submit_one_group(paper_id: str, group: str, body: AnswerBody) -> dict[str, Any]:
    try:
        return submit_group(paper_id, group, body.answers)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这一部分。") from exc


@app.post("/api/papers/{paper_id}/groups/{group}/reopen")
def reopen_one_group(paper_id: str, group: str) -> dict[str, Any]:
    try:
        return reopen_group(paper_id, group)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这一部分。") from exc


@app.get("/api/papers/{paper_id}/audio")
def paper_audio(paper_id: str) -> dict[str, Any]:
    if get_paper_row(paper_id) is None:
        raise HTTPException(404, "没有找到这份练习卷。")
    return {"audio": list_audio(paper_id)}


@app.post("/api/papers/{paper_id}/audio")
async def upload_audio(paper_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    data = await _read_upload(file, MAX_AUDIO)
    try:
        saved = save_audio(paper_id, file.filename or "audio.mp3", data)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这份练习卷。") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return saved


@app.get("/api/papers/{paper_id}/audio/{audio_id}")
def read_audio(paper_id: str, audio_id: str) -> FileResponse:
    try:
        path, mime, filename = audio_file(paper_id, audio_id)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这段音频。") from exc
    return FileResponse(path, media_type=mime, filename=filename)


@app.delete("/api/papers/{paper_id}/audio/{audio_id}")
def remove_audio(paper_id: str, audio_id: str) -> dict[str, bool]:
    if not delete_audio(paper_id, audio_id):
        raise HTTPException(404, "没有找到这段音频。")
    return {"ok": True}


@app.post("/api/papers/{paper_id}/submit")
def submit(paper_id: str, body: AnswerBody) -> dict[str, Any]:
    result = submit_paper(paper_id, body.answers)
    if result is None:
        raise HTTPException(404, "没有找到这份练习卷。")
    return result


@app.get("/api/papers/{paper_id}/model/{question_id}")
def writing_model(paper_id: str, question_id: str) -> dict[str, str]:
    text = model_answer(paper_id, question_id)
    if text is None:
        raise HTTPException(404, "没有找到这道写作或翻译题。")
    return {"model_answer": text}


@app.get("/api/attempts/{attempt_id}")
def attempt(attempt_id: str) -> dict[str, Any]:
    detail = get_attempt(attempt_id)
    if detail is None:
        raise HTTPException(404, "没有找到这次交卷记录。")
    return detail


@app.get("/api/wrong")
def wrong(status: str = "open") -> dict[str, Any]:
    if status not in {"open", "mastered", "all"}:
        status = "open"
    return list_wrong(status)


@app.post("/api/wrong/session")
def retry_session(body: SessionBody) -> dict[str, Any]:
    try:
        paper = wrong_session(body.ids, body.all_open)
    except KeyError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"paper": paper}


@app.post("/api/wrong/submit")
def retry_submit(body: AnswerBody) -> dict[str, Any]:
    try:
        return submit_wrong(body.answers)
    except KeyError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/wrong/{item_id}/mastered")
def master(item_id: str, body: MasterBody) -> dict[str, bool]:
    if not set_mastered(item_id, body.mastered):
        raise HTTPException(404, "没有找到这道错题。")
    return {"ok": True}


@app.delete("/api/wrong/{item_id}")
def remove_wrong(item_id: str) -> dict[str, bool]:
    if not delete_wrong(item_id):
        raise HTTPException(404, "没有找到这道错题。")
    return {"ok": True}


@app.get("/api/unparsed/{item_id}")
def read_unparsed(item_id: str) -> dict[str, Any]:
    row = get_unparsed(item_id)
    if row is None:
        raise HTTPException(404, "没有找到这份材料。")
    return {
        "id": row["id"],
        "source_name": row["source_name"],
        "reason": row["reason"],
        "raw_text": row["raw_text"] or "",
        "created_at": row["created_at"],
    }


@app.delete("/api/unparsed/{item_id}")
def remove_unparsed(item_id: str) -> dict[str, bool]:
    if not delete_unparsed(item_id):
        raise HTTPException(404, "没有找到这份材料。")
    return {"ok": True}


@app.post("/api/unparsed/{item_id}/save")
def save_unparsed_as_paper(item_id: str) -> dict[str, Any]:
    try:
        return promote_unparsed(item_id)
    except KeyError as exc:
        raise HTTPException(404, "没有找到这份材料。") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


async def _read_upload(file: UploadFile, limit: int = MAX_FILE) -> bytes:
    data = await file.read()
    if len(data) > limit:
        raise HTTPException(400, "文件太大。")
    return data


def data_dir_upload(filename: str, data: bytes) -> Path:
    folder = vocab_dir().parent / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    safe = Path(filename).name or "upload.zip"
    target = folder / safe
    target.write_bytes(data)
    return target


app.mount("/static", StaticFiles(directory=STATIC), name="static")
