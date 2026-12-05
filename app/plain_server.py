"""Same routes as the FastAPI app, served by the standard library.

Android builds cannot install pydantic-core (no wheel for that device).
The tablet therefore starts this server. Grading, papers, and the word
table are still the modules under app/.
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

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

STATIC = Path(__file__).resolve().parents[1] / "static"
MAX_FILE = 30_000_000
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def boot() -> None:
    init_db()
    seed_dir().mkdir(parents=True, exist_ok=True)
    vocab_dir().mkdir(parents=True, exist_ok=True)
    ensure_loaded()
    if os.environ.get("CET_AUTOSCAN", "1") == "1":
        scan()


class StudyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        self._guard(lambda: self._get(*_split(self.path)))

    def do_POST(self) -> None:  # noqa: N802
        self._guard(lambda: self._post(*_split(self.path)))

    def do_PUT(self) -> None:  # noqa: N802
        self._guard(lambda: self._put(*_split(self.path)))

    def do_DELETE(self) -> None:  # noqa: N802
        self._guard(lambda: self._delete(*_split(self.path)))

    def _guard(self, call) -> None:
        try:
            call()
        except ApiError as exc:
            self._json({"detail": exc.detail}, exc.status)
        except Exception:
            import traceback

            traceback.print_exc()
            self._json({"detail": "请求没有成功"}, 500)

    def _get(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/":
            self._file(STATIC / "index.html", "text/html; charset=utf-8", "no-cache")
            return
        if path == "/api/health":
            self._json({"ok": "true"})
            return
        if path == "/api/home":
            self._json(
                {
                    "papers": list_papers(),
                    "unparsed": list_unparsed(),
                    "vocab": INDEX.status(),
                    "seed_dir": str(seed_dir().resolve()),
                }
            )
            return
        if path == "/api/vocab/status":
            self._json(INDEX.status())
            return
        if path == "/api/vocab/lookup":
            self._json({"items": INDEX.search(_one(query, "q"))})
            return
        if path == "/api/papers":
            self._json({"papers": list_papers()})
            return
        if path == "/api/wrong":
            status = _one(query, "status") or "open"
            if status not in {"open", "mastered", "all"}:
                status = "open"
            self._json(list_wrong(status))
            return
        audio_one = _match(path, r"/api/papers/([^/]+)/audio/([^/]+)")
        if audio_one:
            try:
                file_path, mime, _name = audio_file(audio_one[0], audio_one[1])
            except KeyError as exc:
                raise ApiError(404, "没有找到这段音频。") from exc
            self._send_audio(file_path, mime)
            return
        audio_list = _match(path, r"/api/papers/([^/]+)/audio")
        if audio_list:
            if get_paper_row(audio_list[0]) is None:
                raise ApiError(404, "没有找到这份练习卷。")
            self._json({"audio": list_audio(audio_list[0])})
            return
        model = _match(path, r"/api/papers/([^/]+)/model/([^/]+)")
        if model:
            text = model_answer(model[0], model[1])
            if text is None:
                raise ApiError(404, "没有找到这道写作或翻译题。")
            self._json({"model_answer": text})
            return
        paper = _match(path, r"/api/papers/([^/]+)")
        if paper:
            row = get_paper_row(paper[0])
            if row is None:
                raise ApiError(404, "没有找到这份练习卷。")
            mode = _one(query, "mode") or "practice"
            if mode not in {"practice", "edit"}:
                mode = "practice"
            self._json(paper_document(row, mode))
            return
        attempt = _match(path, r"/api/attempts/([^/]+)")
        if attempt:
            detail = get_attempt(attempt[0])
            if detail is None:
                raise ApiError(404, "没有找到这次交卷记录。")
            self._json(detail)
            return
        unparsed = _match(path, r"/api/unparsed/([^/]+)")
        if unparsed:
            row = get_unparsed(unparsed[0])
            if row is None:
                raise ApiError(404, "没有找到这份材料。")
            self._json(
                {
                    "id": row["id"],
                    "source_name": row["source_name"],
                    "reason": row["reason"],
                    "raw_text": row["raw_text"] or "",
                    "created_at": row["created_at"],
                }
            )
            return
        if path.startswith("/static/"):
            self._static(path[len("/static/") :])
            return
        raise ApiError(404, "没有这一页。")

    def _post(self, path: str, _query: dict[str, list[str]]) -> None:
        if path == "/api/vocab/upload":
            filename, data = self._upload()
            try:
                merged = merge_bytes(filename or "vocab.csv", data)
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
            self._json(INDEX.status() | merged)
            return
        if path == "/api/vocab/restore":
            try:
                restore_default()
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
            self._json(INDEX.status())
            return
        if path == "/api/annotate":
            body = self._json_body()
            texts = body.get("texts") if isinstance(body.get("texts"), dict) else {}
            self._json({"texts": annotate_many(texts, bool(body.get("include_common")))})
            return
        if path == "/api/import":
            self._json(_import_upload(*self._upload()))
            return
        if path == "/api/scan":
            self._json({"batch": True, **scan()})
            return
        group_submit = _match(path, r"/api/papers/([^/]+)/groups/([^/]+)/submit")
        if group_submit:
            body = self._json_body()
            try:
                self._json(submit_group(group_submit[0], group_submit[1], _answers(body)))
            except KeyError as exc:
                raise ApiError(404, "没有找到这一部分。") from exc
            return
        group_reopen = _match(path, r"/api/papers/([^/]+)/groups/([^/]+)/reopen")
        if group_reopen:
            try:
                self._json(reopen_group(group_reopen[0], group_reopen[1]))
            except KeyError as exc:
                raise ApiError(404, "没有找到这一部分。") from exc
            return
        section_submit = _match(path, r"/api/papers/([^/]+)/sections/([^/]+)/submit")
        if section_submit:
            body = self._json_body()
            try:
                self._json(submit_section(section_submit[0], section_submit[1], _answers(body)))
            except KeyError as exc:
                raise ApiError(404, "没有找到这一部分。") from exc
            return
        audio_upload = _match(path, r"/api/papers/([^/]+)/audio")
        if audio_upload:
            filename, data = self._upload(MAX_AUDIO)
            try:
                self._json(save_audio(audio_upload[0], filename, data))
            except KeyError as exc:
                raise ApiError(404, "没有找到这份练习卷。") from exc
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
            return
        if path == "/api/papers":
            body = self._json_body()
            try:
                saved = save_paper(_paper(body), _text(body, "raw_text"), _text(body, "source_name"), None)
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
            self._json(saved)
            return
        reparse = _match(path, r"/api/papers/([^/]+)/reparse")
        if reparse:
            row = get_paper_row(reparse[0])
            if row is None:
                raise ApiError(404, "没有找到这份练习卷。")
            raw = row["raw_text"] or ""
            if not raw.strip():
                raise ApiError(400, "没有留下原文，没法重新解析。")
            doc = parse_document(raw, row["source_name"] or "")
            doc.pop("raw_text", None)
            self._json(
                {
                    "paper": doc,
                    "raw_text": raw,
                    "source_name": row["source_name"] or "",
                    "error": doc.get("error"),
                }
            )
            return
        submit = _match(path, r"/api/papers/([^/]+)/submit")
        if submit:
            result = submit_paper(submit[0], _answers(self._json_body()))
            if result is None:
                raise ApiError(404, "没有找到这份练习卷。")
            self._json(result)
            return
        if path == "/api/wrong/session":
            body = self._json_body()
            ids = body.get("ids") if isinstance(body.get("ids"), list) else []
            try:
                paper = wrong_session([str(item) for item in ids], bool(body.get("all_open")))
            except KeyError as exc:
                raise ApiError(400, str(exc)) from exc
            self._json({"paper": paper})
            return
        if path == "/api/wrong/submit":
            try:
                self._json(submit_wrong(_answers(self._json_body())))
            except KeyError as exc:
                raise ApiError(400, str(exc)) from exc
            return
        mastered = _match(path, r"/api/wrong/([^/]+)/mastered")
        if mastered:
            body = self._json_body()
            flag = True if "mastered" not in body else bool(body.get("mastered"))
            if not set_mastered(mastered[0], flag):
                raise ApiError(404, "没有找到这道错题。")
            self._json({"ok": True})
            return
        save_text = _match(path, r"/api/unparsed/([^/]+)/save")
        if save_text:
            try:
                self._json(promote_unparsed(save_text[0]))
            except KeyError as exc:
                raise ApiError(404, "没有找到这份材料。") from exc
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
            return
        raise ApiError(404, "没有这一页。")

    def _put(self, path: str, _query: dict[str, list[str]]) -> None:
        section = _match(path, r"/api/papers/([^/]+)/sections/([^/]+)")
        if section:
            body = self._json_body()
            try:
                self._json(save_section_answers(section[0], section[1], _answers(body)))
            except KeyError as exc:
                raise ApiError(404, "没有找到这一部分。") from exc
            return
        paper = _match(path, r"/api/papers/([^/]+)")
        if not paper:
            raise ApiError(404, "没有这一页。")
        body = self._json_body()
        try:
            saved = save_paper(_paper(body), _text(body, "raw_text"), _text(body, "source_name"), None, paper[0])
        except KeyError as exc:
            raise ApiError(404, "没有找到这份练习卷。") from exc
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        self._json(saved)

    def _delete(self, path: str, _query: dict[str, list[str]]) -> None:
        audio_one = _match(path, r"/api/papers/([^/]+)/audio/([^/]+)")
        if audio_one:
            if not delete_audio(audio_one[0], audio_one[1]):
                raise ApiError(404, "没有找到这段音频。")
            self._json({"ok": True})
            return
        paper = _match(path, r"/api/papers/([^/]+)")
        if paper:
            if not delete_paper(paper[0]):
                raise ApiError(404, "没有找到这份练习卷。")
            self._json({"ok": True})
            return
        wrong = _match(path, r"/api/wrong/([^/]+)")
        if wrong:
            if not delete_wrong(wrong[0]):
                raise ApiError(404, "没有找到这道错题。")
            self._json({"ok": True})
            return
        unparsed = _match(path, r"/api/unparsed/([^/]+)")
        if unparsed:
            if not delete_unparsed(unparsed[0]):
                raise ApiError(404, "没有找到这份材料。")
            self._json({"ok": True})
            return
        raise ApiError(404, "没有这一页。")

    def _static(self, relative: str) -> None:
        target = (STATIC / relative).resolve()
        root = STATIC.resolve()
        if root not in target.parents and target != root:
            raise ApiError(404, "没有这一页。")
        if not target.is_file():
            raise ApiError(404, "没有这一页。")
        self._file(target, MIME.get(target.suffix.lower(), "application/octet-stream"), "no-cache")

    def _file(self, path: Path, mime: str, cache: str) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload: Any, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_FILE:
            raise ApiError(400, "文件超过 30MB。")
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            return {}
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, "请求不是合法的 JSON。") from exc
        if not isinstance(body, dict):
            raise ApiError(400, "请求不是合法的 JSON。")
        return body

    def _send_audio(self, path: Path, mime: str) -> None:
        size = path.stat().st_size
        start, end = 0, size - 1
        status = 200
        header = self.headers.get("Range")
        if header and header.startswith("bytes="):
            piece = header.split("=", 1)[1].split(",")[0].strip()
            left, _, right = piece.partition("-")
            if left:
                start = max(0, int(left))
            if right:
                end = min(size - 1, int(right))
            elif left:
                end = size - 1
            if start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = 206
        length = end - start + 1
        with path.open("rb") as handle:
            handle.seek(start)
            data = handle.read(length)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data)))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{start + len(data) - 1}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _upload(self, limit: int = MAX_FILE) -> tuple[str, bytes]:
        import cgi

        length = int(self.headers.get("Content-Length") or 0)
        if length > limit:
            raise ApiError(400, "文件太大。")
        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={
                "REQUEST_METHOD": "POST",
                "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                "CONTENT_LENGTH": str(length),
            },
        )
        if "file" not in form:
            raise ApiError(400, "没有收到文件。")
        item = form["file"]
        filename = getattr(item, "filename", None) or "upload"
        blob = item.file.read() if getattr(item, "file", None) is not None else item.value
        if isinstance(blob, str):
            blob = blob.encode("utf-8")
        if len(blob) > limit:
            raise ApiError(400, "文件太大。")
        return filename, blob


def make_server(host: str, port: int) -> ThreadingHTTPServer:
    boot()
    server = ThreadingHTTPServer((host, port), StudyHandler)
    server.daemon_threads = True
    return server


def serve(host: str, port: int) -> None:
    make_server(host, port).serve_forever()


def _split(raw: str) -> tuple[str, dict[str, list[str]]]:
    parsed = urlsplit(raw)
    path = unquote(parsed.path)
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return path, parse_qs(parsed.query)


def _one(query: dict[str, list[str]], key: str) -> str:
    values = query.get(key) or [""]
    return values[0]


def _match(path: str, pattern: str) -> tuple[str, ...] | None:
    import re

    found = re.fullmatch(pattern, path)
    if not found:
        return None
    return tuple(unquote(part) for part in found.groups())


def _text(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    return "" if value is None else str(value)


def _paper(body: dict[str, Any]) -> dict[str, Any]:
    paper = body.get("paper")
    if not isinstance(paper, dict):
        raise ApiError(400, "没有试卷内容。")
    return paper


def _answers(body: dict[str, Any]) -> dict[str, Any]:
    answers = body.get("answers")
    return answers if isinstance(answers, dict) else {}


def _import_upload(filename: str, data: bytes) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".zip":
        target = _store_upload(filename, data)
        return {"batch": True, **ingest_files(collect(target))}
    if suffix in {".csv", ".xlsx", ".xls"}:
        try:
            merged = merge_bytes(filename, data)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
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


def _store_upload(filename: str, data: bytes) -> Path:
    folder = vocab_dir().parent / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (Path(filename).name or "upload.zip")
    target.write_bytes(data)
    return target
