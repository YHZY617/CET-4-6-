"""Read PDF, Word, and plain text. Scanned PDFs come back with almost no text."""

from __future__ import annotations

import io
import re
from pathlib import Path

import docx
from pypdf import PdfReader


def extract_bytes(filename: str, data: bytes) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf":
        return extract_pdf(data)
    if ext == ".docx":
        return extract_docx(data)
    if ext == ".doc":
        raise ValueError("暂不支持旧版 .doc。请在 Word 里另存为 .docx 后再上传。")
    if ext in {".txt", ".text", ".md"}:
        return decode_text(data)
    raise ValueError("请上传 PDF、Word（.docx）或 txt。")


def extract_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("这份 PDF 打不开。文件可能损坏，或不是真正的 PDF。") from exc
    if reader.is_encrypted:
        try:
            ok = reader.decrypt("")
        except Exception as exc:
            raise ValueError("这份 PDF 有密码，无法读取。") from exc
        if not ok:
            raise ValueError("这份 PDF 有密码，无法读取。")
    parts: list[str] = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:
            parts.append("")
    return "\n".join(parts).strip()


def extract_docx(data: bytes) -> str:
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("这份 Word 打不开。请确认它是 .docx，且没有密码。") from exc
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells: list[str] = []
            seen: set[str] = set()
            for cell in row.cells:
                text = cell.text.strip()
                if text and text not in seen:
                    seen.add(text)
                    cells.append(text)
            if cells:
                parts.append("  ".join(cells))
    text = "\n".join(parts).strip()
    if not text:
        raise ValueError("这份 Word 里没有提取到文字。")
    return text


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("文本编码认不出来。请另存为 UTF-8。")


def looks_empty(text: str) -> bool:
    return len(re.sub(r"\s+", "", text or "")) < 40
