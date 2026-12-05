"""Import local study files: PDFs, Word, text, and zip archives of extracts.

Answer keys are attached only when a sibling file clearly matches.
Unreadable or unstructured files are kept in a side list instead of being dropped.
"""

from __future__ import annotations

import hashlib
import os
import re
import zipfile
from pathlib import Path
from typing import Any

from app.extract import extract_bytes
from app.parser import apply_key_material, detect_level, parse_document, parse_key_material
from app.paths import data_dir, seed_dir
from app.store import delete_unparsed, get_unparsed, hash_exists, save_paper, save_unparsed
from app.vocab import INDEX, ingest_bytes

PAPER_EXT = {".pdf", ".docx", ".txt", ".text", ".md"}
VOCAB_EXT = {".csv", ".xlsx"}
MAX_FILE = 30_000_000
MAX_ZIP = 80_000_000


def default_roots() -> list[Path]:
    roots: list[Path] = []
    folder = seed_dir()
    if folder.exists():
        roots.append(folder)
    extra = os.environ.get("CET_SEED_DIR")
    if extra:
        roots.append(Path(extra))
    if os.environ.get("CET_SCAN_UPLOADS", "1") == "1":
        uploads = Path("/agent/uploads")
        if uploads.exists():
            roots.append(uploads)
    return roots


def scan(roots: list[Path] | None = None) -> dict[str, Any]:
    files: list[Path] = []
    for root in roots if roots is not None else default_roots():
        files.extend(collect(root))
    return ingest_files(files)


def collect(root: Path) -> list[Path]:
    if not root.exists():
        return []
    candidates = [root] if root.is_file() else [path for path in root.rglob("*") if path.is_file()]
    found: list[Path] = []
    for path in candidates:
        if path.name.startswith(".") or "__MACOSX" in path.parts or path.name == ".gitkeep":
            continue
        if path.suffix.lower() == ".zip":
            found.extend(extract_zip(path))
            continue
        found.append(path)
    return found


def extract_zip(path: Path) -> list[Path]:
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return []
    dest = (data_dir() / "seed-cache" / digest).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    try:
        with zipfile.ZipFile(path) as archive:
            total = 0
            for info in archive.infolist():
                if info.is_dir():
                    continue
                name = info.filename
                if not name or name.startswith("/") or ".." in Path(name).parts or "__MACOSX" in Path(name).parts:
                    continue
                if info.file_size > MAX_FILE:
                    continue
                total += info.file_size
                if total > MAX_ZIP:
                    break
                target = (dest / name).resolve()
                if not str(target).startswith(str(dest)):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists() or target.stat().st_size == 0:
                    with archive.open(info) as src, target.open("wb") as out:
                        out.write(src.read(MAX_FILE))
                extracted.append(target)
    except (zipfile.BadZipFile, OSError):
        return []
    return extracted


def ingest_files(files: list[Path]) -> dict[str, Any]:
    report: dict[str, Any] = {"added": [], "failed": [], "skipped": [], "vocab": None}
    papers: list[Path] = []
    keys: list[Path] = []
    scripts: list[Path] = []
    for path in files:
        role = classify_path(path)
        if role == "vocab":
            _maybe_load_vocab(path, report)
        elif role == "key":
            keys.append(path)
        elif role == "script":
            scripts.append(path)
        elif role == "paper":
            papers.append(path)
    seen: set[str] = set()
    for path in papers:
        _ingest_paper(path, keys, scripts, seen, report)
    return report


def classify_path(path: Path) -> str:
    ext = path.suffix.lower()
    name = path.name
    if ext in {".json", ".tsv"} or name in {".gitkeep"}:
        return "skip"
    if ext in VOCAB_EXT and (_vocab_name(name) or _sample_has_word_column(path)):
        return "vocab"
    if ext in VOCAB_EXT:
        return "skip"
    if ext not in PAPER_EXT:
        return "skip"
    if re.search(r"答案|解析", name):
        return "key"
    if re.search(r"听力原文|录音稿", name) or ("原文" in name and "试题" not in name and "模考" not in name):
        return "script"
    return "paper"


def _ingest_paper(
    path: Path,
    keys: list[Path],
    scripts: list[Path],
    seen: set[str],
    report: dict[str, Any],
) -> None:
    label = display_name(path)
    try:
        data = path.read_bytes()
    except OSError:
        report["failed"].append({"name": label, "reason": "文件读不出来。", "id": None})
        return
    if len(data) > MAX_FILE:
        report["failed"].append({"name": label, "reason": "文件超过 30MB。", "id": None})
        return
    digest = hashlib.sha256(data).hexdigest()
    if digest in seen or hash_exists(digest):
        report["skipped"].append(label)
        return
    seen.add(digest)
    try:
        text = extract_bytes(path.name, data)
    except ValueError as exc:
        item_id = save_unparsed(label, digest, str(exc), "")
        report["failed"].append({"name": label, "reason": str(exc), "id": item_id})
        return
    doc = parse_document(text, label)
    key_path, key_status = best_match(path, keys)
    if key_status == "ambiguous":
        doc["warnings"].append("找到多份可能的答案文件，没有自动对应。可以在预览里自己填。")
    elif key_path is not None:
        _apply_sibling(doc, key_path, "答案")
    script_path, script_status = best_match(path, scripts)
    if script_status == "ok" and script_path is not None:
        _apply_sibling(doc, script_path, "原文")
    questions = [q for section in doc["sections"] for q in section["questions"]]
    if doc.get("error") or not questions:
        reason = doc.get("error") or "没有识别出题目。"
        item_id = save_unparsed(label, digest, reason, text)
        report["failed"].append({"name": label, "reason": reason, "id": item_id})
        return
    try:
        saved = save_paper(doc, text, label, digest)
    except ValueError as exc:
        report["failed"].append({"name": label, "reason": str(exc), "id": None})
        return
    report["added"].append(
        {
            "id": saved["id"],
            "title": saved["title"],
            "level": saved["level"],
            "questions": saved["questions"],
            "name": label,
        }
    )


def _apply_sibling(doc: dict[str, Any], path: Path, kind: str) -> None:
    try:
        text = extract_bytes(path.name, path.read_bytes())
    except ValueError:
        doc["warnings"].append(f"找到了{kind}文件 {path.name}，但没有读出文字。")
        return
    if not text.strip():
        return
    material = parse_key_material(text)
    if kind == "原文" and not material.get("script"):
        material["script"] = text.strip()
    notes = apply_key_material(doc, material)
    doc["warnings"].extend(notes)
    doc["warnings"].append(f"已尝试对照{kind}文件：{path.name}")


def _maybe_load_vocab(path: Path, report: dict[str, Any]) -> None:
    if report["vocab"] is not None or INDEX.count:
        report["skipped"].append(path.name)
        return
    try:
        count = ingest_bytes(path.name, path.read_bytes(), "builtin")
    except ValueError as exc:
        report["failed"].append({"name": path.name, "reason": str(exc), "id": None})
        return
    report["vocab"] = {"count": count, "filename": path.name, "source": "builtin"}


def best_match(path: Path, candidates: list[Path]) -> tuple[Path | None, str]:
    scored: list[tuple[int, Path]] = []
    for candidate in candidates:
        shared = file_tokens(path) & file_tokens(candidate)
        distinctive = shared - {"四级", "六级", "cet-4", "cet-6", "cet4", "cet6"}
        score = len(distinctive)
        if score == 0 and _mock_key_pair(path, candidate):
            score = 1
        elif score == 0 and _stem_overlap(path, candidate) and _same_level(path, candidate):
            score = 1
        if score:
            scored.append((score, candidate))
    if not scored:
        return None, "none"
    scored.sort(key=lambda item: (-item[0], item[1].name))
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None, "ambiguous"
    return scored[0][1], "ok"


def _level_flags(path: Path) -> tuple[bool, bool]:
    name = path.stem.replace("四六级", " ")
    return ("四级" in name or bool(re.search(r"cet-?\s*4", name, re.I))), (
        "六级" in name or bool(re.search(r"cet-?\s*6", name, re.I))
    )


def _same_level(left: Path, right: Path) -> bool:
    left4, left6 = _level_flags(left)
    right4, right6 = _level_flags(right)
    return (left4 and right4 and not (left6 or right6)) or (left6 and right6 and not (left4 or right4))


def _mock_key_pair(paper: Path, key: Path) -> bool:
    """Pair a mock paper (文件名含「模考」或「模拟」) with a same-level answer file."""
    paper_name = paper.stem.replace("四六级", " ")
    key_name = key.stem.replace("四六级", " ")
    if "模考" not in paper_name and "模拟" not in paper_name:
        return False
    if "答案" not in key.stem and "解析" not in key.stem:
        return False
    return _same_level(paper, key)


def file_tokens(path: Path) -> set[str]:
    blob = f"{path.stem} {path.parent.name}"
    blob = blob.replace("四六级", " ")
    blob = re.sub(r"答案|解析|听力原文|录音稿|原文|参考|试题|试卷", "", blob)
    found = re.findall(r"四级|六级|cet-?\s*[46]|模考\s*\d+|模拟\s*\d+|\d+", blob, re.I)
    return {re.sub(r"\s+", "", item).lower() for item in found}


def _stem_overlap(left: Path, right: Path) -> bool:
    a = re.sub(r"(答案|解析|原文|听力原文|录音稿)", "", left.stem)
    b = re.sub(r"(答案|解析|原文|听力原文|录音稿)", "", right.stem)
    a, b = a.strip(), b.strip()
    return bool(a and b and (a in b or b in a))


def display_name(path: Path) -> str:
    roots = [data_dir() / "seed-cache", seed_dir(), Path("/agent/uploads")]
    resolved = path.resolve()
    for root in roots:
        try:
            relative = resolved.relative_to(root.resolve())
        except (ValueError, OSError):
            continue
        parts = list(relative.parts)
        if root.name == "seed-cache" and parts and re.fullmatch(r"[0-9a-f]{16}", parts[0]):
            parts = parts[1:]
        return "/".join(parts) or path.name
    return path.name


def _vocab_name(name: str) -> bool:
    folded = name.lower()
    return "词频" in name or "vocab" in folded


def _sample_has_word_column(path: Path) -> bool:
    try:
        sample = path.read_bytes()[:6000]
    except OSError:
        return False
    return "单词".encode("utf-8") in sample or "单词".encode("gb18030", errors="ignore") in sample


def promote_unparsed(item_id: str) -> dict[str, Any]:
    row = get_unparsed(item_id)
    if row is None:
        raise KeyError(item_id)
    text = row["raw_text"] or ""
    if not text.strip():
        raise ValueError("这份材料没有文字，存不成练习卷。")
    doc = {
        "title": row["source_name"] or "未命名材料",
        "level": detect_level(row["source_name"] or "", text[:2000]),
        "warnings": ["这是从未能自动拆题的原文保存的，题目需要自己加。"],
        "error": None,
        "sections": [
            {
                "kind": "reading",
                "title": "原文",
                "directions": "",
                "passage": text[:100000],
                "script": "",
                "choices": [],
                "questions": [],
            }
        ],
    }
    saved = save_paper(doc, text, row["source_name"] or "", row["source_hash"])
    delete_unparsed(item_id)
    return saved
