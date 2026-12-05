"""Frequency-table load, lookup, and light lemmatization.

The bundled table uses these columns when it is present:
单词, 出现次数, 文档频数, 排名, 中文释义, 固定搭配、常见短语及含义.
"""

from __future__ import annotations

import csv
import io
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from openpyxl import load_workbook

from app.db import connect
from app.paths import custom_vocab_path, default_vocab_path, seed_dir, vocab_dir

WORD_ALIASES = ("单词", "词汇", "英文", "word", "vocabulary")
COUNT_ALIASES = ("出现次数", "次数", "词频", "count", "frequency", "freq")
DOC_ALIASES = ("文档频数", "文档频率", "doc_freq", "docfreq", "df")
RANK_ALIASES = ("排名", "rank")
DEF_ALIASES = ("中文释义", "释义", "中文", "definition", "meaning")
COL_ALIASES = (
    "固定搭配、常见短语及含义",
    "固定搭配",
    "常见短语",
    "搭配",
    "短语",
    "collocations",
    "phrases",
)

FIELDS = (
    ("word", WORD_ALIASES),
    ("collocations", COL_ALIASES),
    ("definition", DEF_ALIASES),
    ("doc_freq", DOC_ALIASES),
    ("count", COUNT_ALIASES),
    ("rank", RANK_ALIASES),
)

IRREGULAR = {
    "was": "be",
    "were": "be",
    "been": "be",
    "being": "be",
    "is": "be",
    "are": "be",
    "am": "be",
    "had": "have",
    "has": "have",
    "did": "do",
    "does": "do",
    "done": "do",
    "went": "go",
    "gone": "go",
    "made": "make",
    "took": "take",
    "taken": "take",
    "came": "come",
    "saw": "see",
    "seen": "see",
    "got": "get",
    "gotten": "get",
    "gave": "give",
    "given": "give",
    "found": "find",
    "thought": "think",
    "knew": "know",
    "known": "know",
    "told": "tell",
    "said": "say",
    "felt": "feel",
    "left": "leave",
    "became": "become",
    "began": "begin",
    "begun": "begin",
    "kept": "keep",
    "held": "hold",
    "brought": "bring",
    "bought": "buy",
    "built": "build",
    "caught": "catch",
    "chose": "choose",
    "chosen": "choose",
    "drove": "drive",
    "driven": "drive",
    "ate": "eat",
    "eaten": "eat",
    "fell": "fall",
    "fallen": "fall",
    "forgot": "forget",
    "forgotten": "forget",
    "grew": "grow",
    "grown": "grow",
    "heard": "hear",
    "hid": "hide",
    "hidden": "hide",
    "led": "lead",
    "lost": "lose",
    "meant": "mean",
    "met": "meet",
    "paid": "pay",
    "ran": "run",
    "rose": "rise",
    "risen": "rise",
    "sold": "sell",
    "sent": "send",
    "sat": "sit",
    "spoke": "speak",
    "spoken": "speak",
    "spent": "spend",
    "stood": "stand",
    "taught": "teach",
    "understood": "understand",
    "wore": "wear",
    "worn": "wear",
    "won": "win",
    "wrote": "write",
    "written": "write",
    "children": "child",
    "men": "man",
    "women": "woman",
    "teeth": "tooth",
    "feet": "foot",
    "mice": "mouse",
    "better": "good",
    "best": "good",
    "worse": "bad",
    "worst": "bad",
}


@dataclass
class Entry:
    word: str
    display: str
    count: int | None
    doc_freq: int | None
    rank: int | None
    definition: str
    collocations: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "word": self.display or self.word,
            "count": self.count,
            "doc_freq": self.doc_freq,
            "rank": self.rank,
            "definition": self.definition,
            "collocations": self.collocations,
        }

    def as_record(self) -> dict[str, Any]:
        return {
            "word": self.word,
            "display": self.display or self.word,
            "count": self.count,
            "doc_freq": self.doc_freq,
            "rank": self.rank,
            "definition": self.definition or "",
            "collocations": self.collocations or "",
        }


class VocabIndex:
    def __init__(self) -> None:
        self.by_word: dict[str, Entry] = {}
        self.source = "empty"
        self.filename = ""
        self.count = 0

    def status(self) -> dict[str, Any]:
        labels = {
            "builtin": "内置词表",
            "custom": "你上传的词表",
            "empty": "尚未载入",
        }
        return {
            "count": self.count,
            "source": self.source,
            "source_label": labels.get(self.source, self.source),
            "filename": self.filename,
            "ready": self.count > 0,
            "default_available": default_vocab_path().is_file(),
        }

    def lookup(self, surface: str) -> tuple[Entry | None, str | None]:
        word = surface.lower().strip("'_")
        if not word:
            return None, None
        hit = self.by_word.get(word)
        if hit:
            return hit, word
        for cand in lemma_candidates(word):
            hit = self.by_word.get(cand)
            if hit:
                return hit, cand
        return None, None

    def search(self, query: str, limit: int = 30) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            return []
        limit = max(1, min(limit, 50))
        if re.search(r"[\u4e00-\u9fff]", q):
            rows = [
                e
                for e in self.by_word.values()
                if q in (e.definition or "") or q in (e.collocations or "")
            ]
            rows.sort(key=lambda e: (e.rank is None, e.rank or 10**9))
            return [e.as_dict() for e in rows[:limit]]
        ql = q.lower()
        exact = self.by_word.get(ql)
        starts = []
        contains = []
        for key, entry in self.by_word.items():
            if key == ql:
                continue
            if key.startswith(ql):
                starts.append(entry)
            elif ql in key:
                contains.append(entry)
        starts.sort(key=lambda e: (e.rank is None, e.rank or 10**9, e.word))
        contains.sort(key=lambda e: (e.rank is None, e.rank or 10**9, e.word))
        ordered: list[Entry] = []
        if exact:
            ordered.append(exact)
        ordered.extend(starts)
        ordered.extend(contains)
        return [e.as_dict() for e in ordered[:limit]]


INDEX = VocabIndex()


def lemma_candidates(word: str) -> list[str]:
    cands: list[str] = []
    if word in IRREGULAR:
        cands.append(IRREGULAR[word])
    if word.endswith("'s") or word.endswith("’s"):
        cands.append(word[:-2])
    if word.endswith("ies") and len(word) > 4:
        cands.append(word[:-3] + "y")
    if word.endswith("es") and len(word) > 4:
        cands.append(word[:-2])
        cands.append(word[:-1])
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        cands.append(word[:-1])
    if word.endswith("ing") and len(word) > 5:
        cands.append(word[:-3])
        cands.append(word[:-3] + "e")
        if word[-4] == word[-5]:
            cands.append(word[:-4])
    if word.endswith("ed") and len(word) > 4:
        cands.append(word[:-2])
        cands.append(word[:-2] + "e")
        if len(word) > 5 and word[-3] == word[-4]:
            cands.append(word[:-3])
    out: list[str] = []
    seen = {word}
    for cand in cands:
        if cand and len(cand) >= 3 and cand not in seen:
            seen.add(cand)
            out.append(cand)
    return out


def _norm_header(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().lower()


def _header_map(headers: list[str]) -> dict[str, int]:
    used: set[int] = set()
    found: dict[str, int] = {}
    normalized = [_norm_header(h) for h in headers]
    for field, aliases in FIELDS:
        alias_norms = sorted(((_norm_header(a), a) for a in aliases), key=lambda x: len(x[0]), reverse=True)
        for idx, header in enumerate(normalized):
            if idx in used or not header:
                continue
            for alias, _raw in alias_norms:
                if header == alias or (len(alias) >= 2 and alias in header):
                    found[field] = idx
                    used.add(idx)
                    break
            if field in found:
                break
    if "word" not in found:
        raise ValueError(
            "没有找到「单词」列。表头需要能对上：单词、出现次数、文档频数、排名、中文释义、固定搭配、常见短语及含义。"
        )
    return found


def _parse_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _decode_csv(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("这个表格的编码认不出来。请另存为 UTF-8 或 Excel（.xlsx）。")


def rows_from_upload(filename: str, data: bytes) -> list[dict[str, Any]]:
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        return _rows_xlsx(data)
    if name.endswith(".xls"):
        raise ValueError("暂不支持旧版 .xls。请在 Excel 里另存为 .xlsx 或 CSV。")
    if name.endswith(".csv") or name.endswith(".txt"):
        return _rows_csv(data)
    raise ValueError("词表请用 CSV 或 Excel（.xlsx）。")


def _rows_csv(data: bytes) -> list[dict[str, Any]]:
    text = _decode_csv(data)
    sample = text[:2000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = list(reader)
    if not rows:
        raise ValueError("表格是空的。")
    return _records(rows[0], rows[1:])


def _rows_xlsx(data: bytes) -> list[dict[str, Any]]:
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("这个 Excel 打不开。请确认它是 .xlsx，且没有密码。") from exc
    sheet = book.active
    parsed = list(sheet.iter_rows(values_only=True))
    book.close()
    if not parsed:
        raise ValueError("表格是空的。")
    headers = ["" if c is None else str(c) for c in parsed[0]]
    body = [list(row) for row in parsed[1:]]
    return _records(headers, body)


def _records(headers: list[Any], body: Iterable[list[Any]]) -> list[dict[str, Any]]:
    header_text = ["" if h is None else str(h) for h in headers]
    mapping = _header_map(header_text)
    records: list[dict[str, Any]] = []
    for row in body:
        if row is None:
            continue
        cells = list(row)
        raw_word = cells[mapping["word"]] if mapping["word"] < len(cells) else ""
        word = str(raw_word or "").strip()
        if not word:
            continue
        key = word.lower()
        if not re.search(r"[a-z]", key):
            continue

        def cell(field: str) -> Any:
            idx = mapping.get(field)
            if idx is None or idx >= len(cells):
                return None
            return cells[idx]

        # A repeated header row uses the column title "word". The English word
        # "word" in a frequency table has a numeric count or rank, so keep it.
        if key == "word" and _parse_int(cell("count")) is None and _parse_int(cell("rank")) is None:
            continue

        records.append(
            {
                "word": key,
                "display": word,
                "count": _parse_int(cell("count")),
                "doc_freq": _parse_int(cell("doc_freq")),
                "rank": _parse_int(cell("rank")),
                "definition": str(cell("definition") or "").strip(),
                "collocations": str(cell("collocations") or "").strip(),
            }
        )
    if not records:
        raise ValueError("表格里没有读到英文单词。请检查「单词」列。")
    return _merge(records)


def _merge(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in records:
        prev = merged.get(row["word"])
        if not prev:
            merged[row["word"]] = row
            continue
        prev_rank = prev["rank"] if prev["rank"] is not None else 10**12
        row_rank = row["rank"] if row["rank"] is not None else 10**12
        keep, other = (row, prev) if row_rank < prev_rank else (prev, row)
        if row_rank == prev_rank:
            prev_count = prev["count"] or 0
            row_count = row["count"] or 0
            keep, other = (row, prev) if row_count > prev_count else (prev, row)
        for field in ("count", "doc_freq", "rank", "definition", "collocations", "display"):
            if keep.get(field) in (None, "") and other.get(field) not in (None, ""):
                keep[field] = other[field]
        if other.get("collocations") and other["collocations"] not in (keep.get("collocations") or ""):
            keep["collocations"] = ((keep.get("collocations") or "") + "\n" + other["collocations"]).strip()
        merged[row["word"]] = keep
    return list(merged.values())


def replace_rows(records: list[dict[str, Any]], source: str, filename: str) -> int:
    with connect() as conn:
        conn.execute("DELETE FROM vocab")
        conn.executemany(
            """
            INSERT INTO vocab (word, display, count, doc_freq, rank, definition, collocations)
            VALUES (:word, :display, :count, :doc_freq, :rank, :definition, :collocations)
            """,
            records,
        )
        conn.execute(
            "INSERT INTO meta(key, value) VALUES('vocab_source', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (source,),
        )
        conn.execute(
            "INSERT INTO meta(key, value) VALUES('vocab_filename', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (filename,),
        )
    _fill_index(records, source, filename)
    return len(records)


def load_index() -> VocabIndex:
    with connect() as conn:
        rows = conn.execute(
            "SELECT word, display, count, doc_freq, rank, definition, collocations FROM vocab"
        ).fetchall()
        source = conn.execute("SELECT value FROM meta WHERE key = 'vocab_source'").fetchone()
        filename = conn.execute("SELECT value FROM meta WHERE key = 'vocab_filename'").fetchone()
    if rows:
        records = [dict(row) for row in rows]
        _fill_index(
            records,
            source["value"] if source else "custom",
            filename["value"] if filename else "",
        )
        return INDEX
    INDEX.by_word = {}
    INDEX.count = 0
    INDEX.source = "empty"
    INDEX.filename = ""
    return INDEX


def _fill_index(records: list[dict[str, Any]], source: str, filename: str) -> None:
    by_word: dict[str, Entry] = {}
    for row in records:
        by_word[row["word"]] = Entry(
            word=row["word"],
            display=row.get("display") or row["word"],
            count=row.get("count"),
            doc_freq=row.get("doc_freq"),
            rank=row.get("rank"),
            definition=row.get("definition") or "",
            collocations=row.get("collocations") or "",
        )
    INDEX.by_word = by_word
    INDEX.count = len(by_word)
    INDEX.source = source
    INDEX.filename = filename


def ensure_loaded() -> VocabIndex:
    vocab_dir().mkdir(parents=True, exist_ok=True)
    load_index()
    if INDEX.count:
        return INDEX
    custom = custom_vocab_path()
    default = default_vocab_path()
    if custom.is_file():
        ingest_file(custom, "custom")
        return INDEX
    if default.is_file():
        ingest_file(default, "builtin")
        return INDEX
    found = discover_vocab_file()
    if found:
        shutil.copyfile(found, default)
        ingest_file(default, "builtin")
    return INDEX


def ingest_file(path: Path, source: str) -> int:
    records = rows_from_upload(path.name, path.read_bytes())
    return replace_rows(records, source, path.name)


def ingest_bytes(filename: str, data: bytes, source: str = "custom") -> int:
    records = rows_from_upload(filename, data)
    vocab_dir().mkdir(parents=True, exist_ok=True)
    if source == "custom":
        custom_vocab_path().write_bytes(data if filename.lower().endswith(".csv") else _records_to_csv_bytes(records))
    elif source == "builtin":
        default_vocab_path().write_bytes(data if filename.lower().endswith(".csv") else _records_to_csv_bytes(records))
    return replace_rows(records, source, filename)


def merge_bytes(filename: str, data: bytes) -> dict[str, int]:
    """Add rows from an uploaded table. Existing words, papers, and the wrong book stay."""
    incoming = rows_from_upload(filename, data)
    if not INDEX.count:
        load_index()
    merged, added, updated = _merge_keep_existing(
        [entry.as_record() for entry in INDEX.by_word.values()],
        incoming,
    )
    vocab_dir().mkdir(parents=True, exist_ok=True)
    custom_vocab_path().write_bytes(_records_to_csv_bytes(merged))
    total = replace_rows(merged, "custom", filename)
    return {"count": total, "added": added, "updated": updated}


def _merge_keep_existing(
    existing: list[dict[str, Any]],
    incoming: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int, int]:
    by_word = {row["word"]: dict(row) for row in existing}
    added = 0
    updated = 0
    for row in incoming:
        prev = by_word.get(row["word"])
        if prev is None:
            by_word[row["word"]] = row
            added += 1
            continue
        changed = False
        for field in ("count", "doc_freq", "rank", "definition", "display"):
            if prev.get(field) in (None, "") and row.get(field) not in (None, ""):
                prev[field] = row[field]
                changed = True
        extra = (row.get("collocations") or "").strip()
        current = prev.get("collocations") or ""
        if extra and extra not in current:
            prev["collocations"] = (current + "\n" + extra).strip()
            changed = True
        if changed:
            updated += 1
    return list(by_word.values()), added, updated


def _records_to_csv_bytes(records: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["单词", "出现次数", "文档频数", "排名", "中文释义", "固定搭配、常见短语及含义"])
    for row in records:
        writer.writerow(
            [
                row.get("display") or row["word"],
                "" if row.get("count") is None else row["count"],
                "" if row.get("doc_freq") is None else row["doc_freq"],
                "" if row.get("rank") is None else row["rank"],
                row.get("definition") or "",
                row.get("collocations") or "",
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def restore_default() -> int:
    path = default_vocab_path()
    if not path.is_file():
        found = discover_vocab_file()
        if not found:
            raise ValueError("没有找到内置词表。把 CSV 放到 data/vocab/default.csv，或在这一页上传。")
        shutil.copyfile(found, path)
    custom = custom_vocab_path()
    if custom.exists():
        custom.unlink()
    return ingest_file(path, "builtin")


def discover_vocab_file() -> Path | None:
    roots = [vocab_dir(), seed_dir()]
    extra = Path("/agent/uploads")
    if extra.exists():
        roots.append(extra)
    best: Path | None = None
    best_size = -1
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if path.name.startswith("."):
                continue
            if path.suffix.lower() not in {".csv", ".xlsx"}:
                continue
            if path.resolve() == custom_vocab_path().resolve():
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            name = path.name
            likely = "词频" in name or "vocab" in name.lower() or path.parent == vocab_dir()
            if not likely and size < 2000:
                continue
            if not likely:
                try:
                    sample = path.read_bytes()[:4000]
                except OSError:
                    continue
                if "单词".encode("utf-8") not in sample and "单词".encode("gb18030", errors="ignore") not in sample:
                    if b"word" not in sample.lower():
                        continue
            if size > best_size:
                best = path
                best_size = size
    return best
