"""Papers, attempts, and the wrong-question notebook."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from typing import Any

from app.db import connect
from app.parser import new_id

KINDS = {
    "writing",
    "listening",
    "banked_cloze",
    "matching",
    "reading",
    "cloze",
    "translation",
    "other",
}
QTYPES = {"single", "fill", "banked", "matching", "writing", "translation"}
OBJECTIVE = {"single", "fill", "banked", "matching"}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="minutes")


def sanitize(doc: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise ValueError("试卷格式不对。")
    title = str(doc.get("title") or "未命名练习").strip()[:200] or "未命名练习"
    level = doc.get("level") if doc.get("level") in {"cet4", "cet6", "unknown"} else "unknown"
    warnings: list[str] = []
    for item in doc.get("warnings") or []:
        if isinstance(item, str) and item.strip():
            warnings.append(item.strip()[:300])
        if len(warnings) >= 40:
            break
    sections: list[dict[str, Any]] = []
    question_count = 0
    for index, raw in enumerate(doc.get("sections") or []):
        if not isinstance(raw, dict) or len(sections) >= 80:
            continue
        questions: list[dict[str, Any]] = []
        for question in raw.get("questions") or []:
            if not isinstance(question, dict) or question_count >= 400:
                continue
            question_count += 1
            qtype = question.get("qtype") if question.get("qtype") in QTYPES else "single"
            options: list[dict[str, str]] = []
            for option in question.get("options") or []:
                if isinstance(option, dict) and str(option.get("key") or "").strip():
                    options.append(
                        {
                            "key": str(option["key"]).strip()[:8],
                            "text": str(option.get("text") or "")[:4000],
                        }
                    )
                if len(options) >= 20:
                    break
            questions.append(
                {
                    "id": keep_id(question.get("id")),
                    "number": str(question.get("number") or "")[:16],
                    "qtype": qtype,
                    "stem": str(question.get("stem") or "")[:8000],
                    "options": options,
                    "answer": str(question.get("answer") or "")[:400],
                    "explanation": str(question.get("explanation") or "")[:8000],
                    "model_answer": str(question.get("model_answer") or "")[:20000],
                }
            )
        choices: list[dict[str, str]] = []
        for option in raw.get("choices") or []:
            if isinstance(option, dict) and str(option.get("key") or "").strip():
                choices.append(
                    {
                        "key": str(option["key"]).strip()[:8],
                        "text": str(option.get("text") or "")[:500],
                    }
                )
            if len(choices) >= 20:
                break
        kind = raw.get("kind") if raw.get("kind") in KINDS else "other"
        sections.append(
            {
                "id": keep_id(raw.get("id")),
                "kind": kind,
                "title": str(raw.get("title") or f"第 {index + 1} 部分")[:200],
                "directions": str(raw.get("directions") or "")[:8000],
                "passage": str(raw.get("passage") or "")[:100000],
                "script": str(raw.get("script") or "")[:100000],
                "choices": choices,
                "questions": questions,
            }
        )
    error = doc.get("error") if isinstance(doc.get("error"), str) else None
    return {
        "title": title,
        "level": level,
        "warnings": warnings,
        "error": error,
        "sections": sections,
    }


def summarize(doc: dict[str, Any]) -> dict[str, Any]:
    kinds: dict[str, int] = {}
    questions = keyed = objective = writing = translation = 0
    for section in doc["sections"]:
        kinds[section["kind"]] = kinds.get(section["kind"], 0) + 1
        for question in section["questions"]:
            questions += 1
            if question["qtype"] == "writing":
                writing += 1
            elif question["qtype"] == "translation":
                translation += 1
            elif question["qtype"] in OBJECTIVE:
                objective += 1
                if str(question.get("answer") or "").strip():
                    keyed += 1
    return {
        "questions": questions,
        "keyed": keyed,
        "objective": objective,
        "writing": writing,
        "translation": translation,
        "kinds": kinds,
    }


def save_paper(
    doc: dict[str, Any],
    raw_text: str = "",
    source_name: str = "",
    source_hash: str | None = None,
    paper_id: str | None = None,
) -> dict[str, Any]:
    clean = sanitize(doc)
    summary = summarize(clean)
    stamp = now()
    raw_text = (raw_text or "")[:400_000]
    source_hash = source_hash or None
    with connect() as conn:
        if paper_id:
            existing = conn.execute("SELECT id, created_at, source_hash, source_name, raw_text FROM papers WHERE id = ?", (paper_id,)).fetchone()
            if existing is None:
                raise KeyError(paper_id)
            if not raw_text:
                raw_text = existing["raw_text"] or ""
            if not source_name:
                source_name = existing["source_name"] or ""
            source_hash = existing["source_hash"]
            conn.execute(
                """
                UPDATE papers
                SET title = ?, level = ?, source_name = ?, raw_text = ?, doc_json = ?, summary_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    clean["title"],
                    clean["level"],
                    source_name,
                    raw_text,
                    json.dumps(clean, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                    stamp,
                    paper_id,
                ),
            )
        else:
            paper_id = new_id()
            try:
                conn.execute(
                    """
                    INSERT INTO papers (id, title, level, source_name, source_hash, raw_text, doc_json, summary_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        paper_id,
                        clean["title"],
                        clean["level"],
                        source_name,
                        source_hash,
                        raw_text,
                        json.dumps(clean, ensure_ascii=False),
                        json.dumps(summary, ensure_ascii=False),
                        stamp,
                        stamp,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("这份材料已经导入过。") from exc
        _sync_wrong(conn, paper_id, clean, stamp)
    return {"id": paper_id, "title": clean["title"], "level": clean["level"], "source_name": source_name, "updated_at": stamp, **summary}


def list_papers() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, title, level, source_name, summary_json, doc_json, updated_at FROM papers ORDER BY updated_at DESC"
        ).fetchall()
        progress_rows = conn.execute(
            "SELECT paper_id, section_id, answers_json, submitted FROM section_progress"
        ).fetchall()
    progress: dict[str, dict[str, str]] = {}
    for item in progress_rows:
        answers = json.loads(item["answers_json"] or "{}")
        progress.setdefault(item["paper_id"], {})[item["section_id"]] = _status(answers, bool(item["submitted"]))
    items = []
    for row in rows:
        summary = json.loads(row["summary_json"])
        doc = json.loads(row["doc_json"])
        items.append(
            {
                "id": row["id"],
                "title": row["title"],
                "level": row["level"],
                "source_name": row["source_name"] or "",
                "updated_at": row["updated_at"],
                "parts": part_summaries(doc, progress.get(row["id"], {})),
                **summary,
            }
        )
    return items


def get_paper_row(paper_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    if row is None:
        return None
    return dict(row)


def paper_document(row: dict[str, Any], mode: str = "edit") -> dict[str, Any]:
    doc = json.loads(row["doc_json"])
    doc["id"] = row["id"]
    doc["source_name"] = row["source_name"] or ""
    doc["updated_at"] = row["updated_at"]
    if mode == "edit":
        doc["raw_text"] = row["raw_text"] or ""
        return doc
    doc.pop("raw_text", None)
    progress = section_progress_map(row["id"])
    doc["parts"] = describe_parts(doc, progress)
    for section in doc["sections"]:
        for question in section["questions"]:
            question["answer"] = ""
            question["explanation"] = ""
            question["model_answer"] = ""
    doc["progress"] = progress
    doc["saved_answers"] = saved_answers(row["id"])
    from app.audio import list_audio

    doc["audio"] = list_audio(row["id"])
    return doc


def delete_paper(paper_id: str) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
        deleted = cur.rowcount > 0
        if deleted:
            conn.execute("DELETE FROM section_progress WHERE paper_id = ?", (paper_id,))
    if deleted:
        from app.audio import discard_paper_audio

        discard_paper_audio(paper_id)
    return deleted


def hash_exists(digest: str) -> bool:
    if not digest:
        return False
    with connect() as conn:
        paper = conn.execute("SELECT 1 FROM papers WHERE source_hash = ?", (digest,)).fetchone()
        if paper:
            return True
        other = conn.execute("SELECT 1 FROM unparsed WHERE source_hash = ?", (digest,)).fetchone()
        return other is not None


def find_question(doc: dict[str, Any], question_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for section in doc["sections"]:
        for question in section["questions"]:
            if question["id"] == question_id:
                return section, question
    return None


def submit_paper(paper_id: str, answers: dict[str, Any]) -> dict[str, Any] | None:
    row = get_paper_row(paper_id)
    if row is None:
        return None
    doc = json.loads(row["doc_json"])
    cleaned = clean_answers(answers)
    detail, wrong_payloads = grade_document(
        doc,
        cleaned,
        title=doc["title"],
        level=doc["level"],
        paper_id=paper_id,
        mode="paper",
    )
    attempt_id = _store_attempt(detail)
    _record_wrong(wrong_payloads, detail["created_at"])
    _mark_sections_submitted(paper_id, doc, cleaned, attempt_id, detail["created_at"])
    detail["attempt_id"] = attempt_id
    return detail


def save_section_answers(paper_id: str, section_id: str, answers: dict[str, Any]) -> dict[str, Any]:
    section = _require_section(paper_id, section_id)
    existing = _progress_row(paper_id, section_id)
    if existing and existing["submitted"]:
        return _public_progress(existing)
    kept = _section_answers(section, clean_answers(answers))
    stamp = now()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO section_progress (paper_id, section_id, answers_json, submitted, attempt_id, updated_at)
            VALUES (?, ?, ?, 0, NULL, ?)
            ON CONFLICT(paper_id, section_id) DO UPDATE SET
              answers_json = excluded.answers_json,
              updated_at = excluded.updated_at
            WHERE section_progress.submitted = 0
            """,
            (paper_id, section_id, json.dumps(kept, ensure_ascii=False), stamp),
        )
    return {"section_id": section_id, "status": _status(kept, False), "attempt_id": ""}


def submit_section(paper_id: str, section_id: str, answers: dict[str, Any]) -> dict[str, Any]:
    row = get_paper_row(paper_id)
    if row is None:
        raise KeyError(paper_id)
    doc = json.loads(row["doc_json"])
    section = _find_section(doc, section_id)
    if section is None:
        raise KeyError(section_id)
    existing = _progress_row(paper_id, section_id)
    if existing and existing["submitted"] and existing["attempt_id"]:
        previous = get_attempt(existing["attempt_id"])
        if previous is not None:
            return previous
    cleaned = _section_answers(section, clean_answers(answers))
    sliced = {
        "title": doc["title"],
        "level": doc["level"],
        "warnings": [],
        "error": None,
        "sections": [section],
    }
    detail, wrong_payloads = grade_document(
        sliced,
        cleaned,
        title=f"{doc['title']} · {section.get('title') or '这一部分'}",
        level=doc["level"],
        paper_id=paper_id,
        mode="section",
    )
    detail["section_id"] = section_id
    attempt_id = _store_attempt(detail)
    _record_wrong(wrong_payloads, detail["created_at"])
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO section_progress (paper_id, section_id, answers_json, submitted, attempt_id, updated_at)
            VALUES (?, ?, ?, 1, ?, ?)
            ON CONFLICT(paper_id, section_id) DO UPDATE SET
              answers_json = excluded.answers_json,
              submitted = 1,
              attempt_id = excluded.attempt_id,
              updated_at = excluded.updated_at
            """,
            (paper_id, section_id, json.dumps(cleaned, ensure_ascii=False), attempt_id, detail["created_at"]),
        )
    detail["attempt_id"] = attempt_id
    return detail


def section_progress_map(paper_id: str) -> dict[str, dict[str, str]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT section_id, answers_json, submitted, attempt_id FROM section_progress WHERE paper_id = ?",
            (paper_id,),
        ).fetchall()
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        answers = json.loads(row["answers_json"] or "{}")
        out[row["section_id"]] = {
            "status": _status(answers, bool(row["submitted"])),
            "attempt_id": row["attempt_id"] or "",
        }
    return out


def saved_answers(paper_id: str) -> dict[str, str]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT answers_json, submitted FROM section_progress WHERE paper_id = ?",
            (paper_id,),
        ).fetchall()
    merged: dict[str, str] = {}
    for row in rows:
        if row["submitted"]:
            continue
        answers = json.loads(row["answers_json"] or "{}")
        if isinstance(answers, dict):
            merged.update({str(key): "" if value is None else str(value) for key, value in answers.items()})
    return merged


def _require_section(paper_id: str, section_id: str) -> dict[str, Any]:
    row = get_paper_row(paper_id)
    if row is None:
        raise KeyError(paper_id)
    section = _find_section(json.loads(row["doc_json"]), section_id)
    if section is None:
        raise KeyError(section_id)
    return section


def _find_section(doc: dict[str, Any], section_id: str) -> dict[str, Any] | None:
    for section in doc.get("sections") or []:
        if section.get("id") == section_id:
            return section
    return None


def _section_answers(section: dict[str, Any], answers: dict[str, str]) -> dict[str, str]:
    allowed = {question["id"] for question in section.get("questions") or []}
    return {key: value for key, value in answers.items() if key in allowed}


def _progress_row(paper_id: str, section_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM section_progress WHERE paper_id = ? AND section_id = ?",
            (paper_id, section_id),
        ).fetchone()
    return dict(row) if row else None


def _public_progress(row: dict[str, Any]) -> dict[str, Any]:
    answers = json.loads(row["answers_json"] or "{}")
    return {
        "section_id": row["section_id"],
        "status": _status(answers, bool(row["submitted"])),
        "attempt_id": row["attempt_id"] or "",
    }


def _status(answers: dict[str, Any], submitted: bool) -> str:
    if submitted:
        return "submitted"
    if any(str(value or "").strip() for value in answers.values()):
        return "active"
    return "none"


def _mark_sections_submitted(
    paper_id: str,
    doc: dict[str, Any],
    answers: dict[str, str],
    attempt_id: str,
    stamp: str,
) -> None:
    with connect() as conn:
        for section in doc.get("sections") or []:
            section_id = section.get("id")
            if not section_id:
                continue
            kept = _section_answers(section, answers)
            conn.execute(
                """
                INSERT INTO section_progress (paper_id, section_id, answers_json, submitted, attempt_id, updated_at)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(paper_id, section_id) DO UPDATE SET
                  answers_json = excluded.answers_json,
                  submitted = 1,
                  attempt_id = excluded.attempt_id,
                  updated_at = excluded.updated_at
                """,
                (paper_id, section_id, json.dumps(kept, ensure_ascii=False), attempt_id, stamp),
            )


GROUP_KINDS = {
    "writing": {"writing"},
    "listening": {"listening"},
    "reading": {"reading", "banked_cloze", "matching", "cloze", "other"},
    "translation": {"translation"},
}
GROUP_LABELS = {"writing": "写作", "listening": "听力", "reading": "阅读", "translation": "翻译"}


def part_summaries(doc: dict[str, Any], statuses: dict[str, str]) -> list[dict[str, Any]]:
    parts = []
    for key in ("writing", "listening", "reading", "translation"):
        sections = [section for section in doc.get("sections") or [] if section.get("kind") in GROUP_KINDS[key]]
        state = _group_status(sections, statuses)
        parts.append({"key": key, "label": GROUP_LABELS[key], "status": state, "sections": len(sections)})
    return parts


def describe_parts(doc: dict[str, Any], progress: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    statuses = {section_id: item.get("status") or "none" for section_id, item in progress.items()}
    parts = part_summaries(doc, statuses)
    for part in parts:
        sections = [section for section in doc.get("sections") or [] if section.get("kind") in GROUP_KINDS[part["key"]]]
        questions = [question for section in sections for question in section.get("questions") or []]
        objective = [question for question in questions if question.get("qtype") not in {"writing", "translation"}]
        kinds: dict[str, int] = {}
        for section in sections:
            kind = section.get("kind") or "other"
            kinds[kind] = kinds.get(kind, 0) + 1
        part["questions"] = len(questions)
        part["objective"] = len(objective)
        part["keyed"] = sum(1 for question in objective if str(question.get("answer") or "").strip())
        part["kinds"] = kinds
        part["correct"] = None
        part["scored"] = None
        if part["status"] == "submitted" and sections:
            correct, scored = _part_score(sections, progress)
            part["correct"] = correct
            part["scored"] = scored
    return parts


def _part_score(sections: list[dict[str, Any]], progress: dict[str, dict[str, str]]) -> tuple[int, int]:
    correct = scored = 0
    seen: set[str] = set()
    loaded: dict[str, dict[str, Any] | None] = {}
    for section in sections:
        item = progress.get(section.get("id") or "") or {}
        attempt_id = item.get("attempt_id") or ""
        if not attempt_id:
            continue
        if attempt_id not in loaded:
            loaded[attempt_id] = get_attempt(attempt_id)
        detail = loaded[attempt_id]
        if not detail:
            continue
        matched = next((item for item in detail.get("sections") or [] if item.get("id") == section.get("id")), None)
        if matched is None:
            continue
        for question in matched.get("questions") or []:
            question_id = question.get("id") or ""
            if not question_id or question_id in seen:
                continue
            if question.get("qtype") in {"writing", "translation"} or not question.get("scored"):
                continue
            seen.add(question_id)
            scored += 1
            if question.get("right"):
                correct += 1
    return correct, scored


def _group_status(sections: list[dict[str, Any]], statuses: dict[str, str]) -> str:
    if not sections:
        return "none"
    marks = [statuses.get(section.get("id") or "", "none") for section in sections]
    if all(mark == "submitted" for mark in marks):
        return "submitted"
    if any(mark in {"active", "submitted"} for mark in marks):
        return "active"
    return "none"


def submit_group(paper_id: str, group: str, answers: dict[str, Any]) -> dict[str, Any]:
    if group not in GROUP_KINDS:
        raise KeyError(group)
    row = get_paper_row(paper_id)
    if row is None:
        raise KeyError(paper_id)
    doc = json.loads(row["doc_json"])
    sections = [section for section in doc.get("sections") or [] if section.get("kind") in GROUP_KINDS[group]]
    if not sections:
        raise KeyError(group)
    cleaned = clean_answers(answers)
    sliced = {
        "title": doc["title"],
        "level": doc["level"],
        "warnings": [],
        "error": None,
        "sections": sections,
    }
    detail, wrong_payloads = grade_document(
        sliced,
        cleaned,
        title=f"{doc['title']} · {GROUP_LABELS[group]}",
        level=doc["level"],
        paper_id=paper_id,
        mode="section",
    )
    detail["group"] = group
    attempt_id = _store_attempt(detail)
    _record_wrong(wrong_payloads, detail["created_at"])
    _mark_sections_submitted(paper_id, sliced, cleaned, attempt_id, detail["created_at"])
    detail["attempt_id"] = attempt_id
    return detail


def reopen_group(paper_id: str, group: str) -> dict[str, bool]:
    if group not in GROUP_KINDS:
        raise KeyError(group)
    row = get_paper_row(paper_id)
    if row is None:
        raise KeyError(paper_id)
    doc = json.loads(row["doc_json"])
    section_ids = [
        section["id"]
        for section in doc.get("sections") or []
        if section.get("kind") in GROUP_KINDS[group] and section.get("id")
    ]
    if not section_ids:
        raise KeyError(group)
    stamp = now()
    marks = ",".join("?" for _ in section_ids)
    with connect() as conn:
        conn.execute(
            f"""
            UPDATE section_progress
            SET submitted = 0, attempt_id = NULL, updated_at = ?
            WHERE paper_id = ? AND section_id IN ({marks})
            """,
            (stamp, paper_id, *section_ids),
        )
    return {"ok": True}


def submit_wrong(answers: dict[str, Any]) -> dict[str, Any]:
    cleaned = clean_answers(answers)
    with connect() as conn:
        if not cleaned:
            rows = []
        else:
            marks = ",".join("?" for _ in cleaned)
            rows = conn.execute(
                f"SELECT * FROM wrong_items WHERE id IN ({marks})",
                list(cleaned.keys()),
            ).fetchall()
    if not rows:
        raise KeyError("没有找到要批改的错题。")
    doc = _doc_from_wrong(rows, reveal=True)
    # Grade against stored keys. Question ids in this synthetic paper are wrong-item ids.
    detail, _payloads = grade_document(
        doc,
        cleaned,
        title="错题重做",
        level=doc["level"],
        paper_id="",
        mode="wrong",
    )
    stamp = detail["created_at"]
    with connect() as conn:
        for section in detail["sections"]:
            for question in section["questions"]:
                if not question["scored"]:
                    continue
                if question["right"]:
                    conn.execute(
                        """
                        UPDATE wrong_items
                        SET user_answer = ?, last_result = 'correct', updated_at = ?
                        WHERE id = ?
                        """,
                        (question["user_answer"], stamp, question["id"]),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE wrong_items
                        SET user_answer = ?, last_result = 'wrong', wrong_count = wrong_count + 1,
                            mastered = 0, updated_at = ?
                        WHERE id = ?
                        """,
                        (question["user_answer"], stamp, question["id"]),
                    )
    attempt_id = _store_attempt(detail)
    detail["attempt_id"] = attempt_id
    return detail


def wrong_session(ids: list[str] | None, all_open: bool) -> dict[str, Any]:
    with connect() as conn:
        if all_open:
            rows = conn.execute(
                "SELECT * FROM wrong_items WHERE mastered = 0 ORDER BY updated_at DESC"
            ).fetchall()
        else:
            wanted = [str(item)[:40] for item in (ids or [])][:200]
            if not wanted:
                rows = []
            else:
                marks = ",".join("?" for _ in wanted)
                rows = conn.execute(
                    f"SELECT * FROM wrong_items WHERE id IN ({marks})",
                    wanted,
                ).fetchall()
                order = {item: index for index, item in enumerate(wanted)}
                rows = sorted(rows, key=lambda row: order.get(row["id"], 999))
    if not rows:
        raise KeyError("没有可重做的错题。")
    return _doc_from_wrong(rows, reveal=False)


def list_wrong(status: str) -> dict[str, Any]:
    where = ""
    if status == "open":
        where = "WHERE mastered = 0"
    elif status == "mastered":
        where = "WHERE mastered = 1"
    with connect() as conn:
        rows = conn.execute(f"SELECT * FROM wrong_items {where} ORDER BY updated_at DESC").fetchall()
        counts = conn.execute(
            "SELECT SUM(CASE WHEN mastered = 0 THEN 1 ELSE 0 END) AS open_n, SUM(CASE WHEN mastered = 1 THEN 1 ELSE 0 END) AS done_n FROM wrong_items"
        ).fetchone()
    items = [_wrong_public(row) for row in rows]
    from app.points import summarize_wrong

    summary = summarize_wrong(
        [
            {
                "stem": row["stem"] or "",
                "passage": row["passage"] or "",
                "script": row["script"] or "",
                "options": json.loads(row["options_json"] or "[]") or json.loads(row["choices_json"] or "[]"),
            }
            for row in rows
        ]
    )
    return {
        "open": counts["open_n"] or 0,
        "mastered": counts["done_n"] or 0,
        "items": items,
        "summary": summary,
    }


def set_mastered(item_id: str, mastered: bool) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE wrong_items SET mastered = ?, updated_at = ? WHERE id = ?",
            (1 if mastered else 0, now(), item_id),
        )
        return cur.rowcount > 0


def delete_wrong(item_id: str) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM wrong_items WHERE id = ?", (item_id,))
        return cur.rowcount > 0


def get_attempt(attempt_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT detail_json FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    if row is None:
        return None
    detail = json.loads(row["detail_json"])
    detail["attempt_id"] = attempt_id
    return detail


def save_unparsed(source_name: str, source_hash: str | None, reason: str, raw_text: str) -> str:
    item_id = new_id()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO unparsed (id, source_name, source_hash, reason, raw_text, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (item_id, source_name[:300], source_hash, reason[:500], (raw_text or "")[:400_000], now()),
        )
    return item_id


def list_unparsed() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, source_name, reason, raw_text, created_at FROM unparsed ORDER BY created_at DESC"
        ).fetchall()
    return [
        {
            "id": row["id"],
            "source_name": row["source_name"],
            "reason": row["reason"],
            "chars": len(row["raw_text"] or ""),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_unparsed(item_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM unparsed WHERE id = ?", (item_id,)).fetchone()
    return dict(row) if row else None


def delete_unparsed(item_id: str) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM unparsed WHERE id = ?", (item_id,))
        return cur.rowcount > 0


def model_answer(paper_id: str, question_id: str) -> str | None:
    row = get_paper_row(paper_id)
    if row is None:
        return None
    doc = json.loads(row["doc_json"])
    found = find_question(doc, question_id)
    if not found:
        return None
    _section, question = found
    if question["qtype"] not in {"writing", "translation"}:
        return None
    return question.get("model_answer") or ""


def grade_document(
    doc: dict[str, Any],
    answers: dict[str, str],
    *,
    title: str,
    level: str,
    paper_id: str,
    mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    correct = wrong_n = ungraded = writing_count = 0
    sections_out: list[dict[str, Any]] = []
    wrong_payloads: list[dict[str, Any]] = []
    for section in doc["sections"]:
        questions_out = []
        for question in section["questions"]:
            user = answers.get(question["id"], "")
            scored, right = judge(question, user)
            if question["qtype"] in {"writing", "translation"}:
                writing_count += 1
            elif scored and right:
                correct += 1
            elif scored and right is False:
                wrong_n += 1
                wrong_payloads.append(_wrong_payload(doc, section, question, user, title, level, paper_id))
            else:
                ungraded += 1
            # A previously saved wrong item can also be updated when a paper retry is correct.
            if mode == "paper" and scored and right:
                wrong_payloads.append(
                    {**_wrong_payload(doc, section, question, user, title, level, paper_id), "_correct_update": True}
                )
            questions_out.append(
                {
                    "id": question["id"],
                    "number": question.get("number") or "",
                    "qtype": question["qtype"],
                    "stem": question.get("stem") or "",
                    "options": question.get("options") or [],
                    "user_answer": user,
                    "answer": question.get("answer") or "",
                    "right": right,
                    "scored": scored,
                    "explanation": question.get("explanation") or "",
                    "model_answer": question.get("model_answer") or "",
                }
            )
        sections_out.append(
            {
                "id": section.get("id") or new_id(),
                "kind": section.get("kind") or "other",
                "title": section.get("title") or "",
                "directions": section.get("directions") or "",
                "passage": section.get("passage") or "",
                "script": section.get("script") or "",
                "choices": section.get("choices") or [],
                "questions": questions_out,
            }
        )
    detail = {
        "title": title,
        "level": level,
        "mode": mode,
        "paper_id": paper_id,
        "correct": correct,
        "wrong": wrong_n,
        "total": correct + wrong_n,
        "ungraded": ungraded,
        "writing_count": writing_count,
        "created_at": now(),
        "sections": sections_out,
    }
    return detail, wrong_payloads


def judge(question: dict[str, Any], user: str) -> tuple[bool, bool | None]:
    if question.get("qtype") not in OBJECTIVE:
        return False, None
    key = str(question.get("answer") or "").strip()
    if not key:
        return False, None
    return True, answers_match(key, user, question.get("qtype") or "single")


def answers_match(key: str, user: str, qtype: str) -> bool:
    user = (user or "").strip()
    if not user:
        return False
    alternatives = [item.strip() for item in re.split(r"[|/／、;；]", key) if item.strip()]
    if qtype == "fill":
        folded = user.lower()
        return any(folded == item.lower() for item in alternatives)
    folded = re.sub(r"[^A-Za-z]", "", user).upper()
    if not folded:
        return False
    for item in alternatives:
        if folded == re.sub(r"[^A-Za-z]", "", item).upper():
            return True
    return False


def clean_answers(raw: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, str] = {}
    for key, value in list(raw.items())[:500]:
        cleaned[str(key)[:40]] = "" if value is None else str(value)[:20000]
    return cleaned


def keep_id(value: Any) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{6,40}", text):
        return text
    return new_id()


def _store_attempt(detail: dict[str, Any]) -> str:
    attempt_id = new_id()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO attempts (id, paper_id, mode, title, created_at, correct, total, ungraded, detail_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                detail.get("paper_id") or "",
                detail.get("mode") or "",
                detail.get("title") or "",
                detail["created_at"],
                detail["correct"],
                detail["total"],
                detail["ungraded"],
                json.dumps(detail, ensure_ascii=False),
            ),
        )
    return attempt_id


def _record_wrong(payloads: list[dict[str, Any]], stamp: str) -> None:
    with connect() as conn:
        for item in payloads:
            correct_update = item.pop("_correct_update", False)
            existing = conn.execute("SELECT id, wrong_count FROM wrong_items WHERE question_id = ?", (item["question_id"],)).fetchone()
            if correct_update:
                if existing:
                    conn.execute(
                        """
                        UPDATE wrong_items
                        SET user_answer = ?, last_result = 'correct', updated_at = ?
                        WHERE question_id = ?
                        """,
                        (item["user_answer"], stamp, item["question_id"]),
                    )
                continue
            if existing:
                conn.execute(
                    """
                    UPDATE wrong_items
                    SET paper_id = ?, paper_title = ?, level = ?, section_kind = ?, section_title = ?,
                        number = ?, qtype = ?, passage = ?, script = ?, directions = ?, stem = ?,
                        options_json = ?, choices_json = ?, answer = ?, explanation = ?,
                        user_answer = ?, wrong_count = ?, mastered = 0, last_result = 'wrong', updated_at = ?
                    WHERE question_id = ?
                    """,
                    (
                        item["paper_id"],
                        item["paper_title"],
                        item["level"],
                        item["section_kind"],
                        item["section_title"],
                        item["number"],
                        item["qtype"],
                        item["passage"],
                        item["script"],
                        item["directions"],
                        item["stem"],
                        item["options_json"],
                        item["choices_json"],
                        item["answer"],
                        item["explanation"],
                        item["user_answer"],
                        (existing["wrong_count"] or 1) + 1,
                        stamp,
                        item["question_id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO wrong_items (
                      id, question_id, paper_id, paper_title, level, section_kind, section_title,
                      number, qtype, passage, script, directions, stem, options_json, choices_json,
                      answer, explanation, user_answer, wrong_count, mastered, last_result, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 'wrong', ?, ?)
                    """,
                    (
                        item["question_id"],
                        item["question_id"],
                        item["paper_id"],
                        item["paper_title"],
                        item["level"],
                        item["section_kind"],
                        item["section_title"],
                        item["number"],
                        item["qtype"],
                        item["passage"],
                        item["script"],
                        item["directions"],
                        item["stem"],
                        item["options_json"],
                        item["choices_json"],
                        item["answer"],
                        item["explanation"],
                        item["user_answer"],
                        stamp,
                        stamp,
                    ),
                )


def _sync_wrong(conn: Any, paper_id: str, doc: dict[str, Any], stamp: str) -> None:
    for section in doc["sections"]:
        for question in section["questions"]:
            conn.execute(
                """
                UPDATE wrong_items
                SET paper_title = ?, level = ?, section_kind = ?, section_title = ?, number = ?, qtype = ?,
                    passage = ?, script = ?, directions = ?, stem = ?, options_json = ?, choices_json = ?,
                    answer = ?, explanation = ?, updated_at = ?
                WHERE question_id = ?
                """,
                (
                    doc["title"],
                    doc["level"],
                    section["kind"],
                    section["title"],
                    question.get("number") or "",
                    question["qtype"],
                    section.get("passage") or "",
                    section.get("script") or "",
                    section.get("directions") or "",
                    question.get("stem") or "",
                    json.dumps(question.get("options") or [], ensure_ascii=False),
                    json.dumps(section.get("choices") or [], ensure_ascii=False),
                    question.get("answer") or "",
                    question.get("explanation") or "",
                    stamp,
                    question["id"],
                ),
            )


def _wrong_payload(
    doc: dict[str, Any],
    section: dict[str, Any],
    question: dict[str, Any],
    user: str,
    title: str,
    level: str,
    paper_id: str,
) -> dict[str, Any]:
    return {
        "question_id": question["id"],
        "paper_id": paper_id,
        "paper_title": title or doc.get("title") or "",
        "level": level or doc.get("level") or "unknown",
        "section_kind": section.get("kind") or "other",
        "section_title": section.get("title") or "",
        "number": question.get("number") or "",
        "qtype": question.get("qtype") or "single",
        "passage": section.get("passage") or "",
        "script": section.get("script") or "",
        "directions": section.get("directions") or "",
        "stem": question.get("stem") or "",
        "options_json": json.dumps(question.get("options") or [], ensure_ascii=False),
        "choices_json": json.dumps(section.get("choices") or [], ensure_ascii=False),
        "answer": question.get("answer") or "",
        "explanation": question.get("explanation") or "",
        "user_answer": user,
    }


def _wrong_public(row: Any) -> dict[str, Any]:
    from app.points import study_item

    options = json.loads(row["options_json"] or "[]")
    choices = json.loads(row["choices_json"] or "[]")
    shown = options if options else choices
    return {
        "id": row["id"],
        "question_id": row["question_id"],
        "paper_id": row["paper_id"],
        "paper_title": row["paper_title"],
        "level": row["level"],
        "section_kind": row["section_kind"],
        "section_title": row["section_title"],
        "number": row["number"],
        "qtype": row["qtype"],
        "stem": row["stem"],
        "passage": row["passage"],
        "script": row["script"] or "",
        "answer": row["answer"],
        "explanation": row["explanation"],
        "user_answer": row["user_answer"],
        "options": options,
        "choices": choices,
        "wrong_count": row["wrong_count"],
        "mastered": bool(row["mastered"]),
        "last_result": row["last_result"],
        "updated_at": row["updated_at"],
        "study": study_item(row["stem"] or "", row["passage"] or "", row["script"] or "", shown),
    }


def _doc_from_wrong(rows: list[Any], reveal: bool) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    for row in rows:
        question = {
            "id": row["id"],
            "number": row["number"] or "",
            "qtype": row["qtype"] if row["qtype"] in QTYPES else "single",
            "stem": row["stem"] or "",
            "options": json.loads(row["options_json"] or "[]"),
            "answer": row["answer"] or "" if reveal else "",
            "explanation": row["explanation"] or "" if reveal else "",
            "model_answer": "",
        }
        key = (row["paper_id"], row["section_kind"], row["passage"] or "")
        if sections and sections[-1]["_key"] == key:
            sections[-1]["questions"].append(question)
        else:
            sections.append(
                {
                    "_key": key,
                    "id": new_id(),
                    "kind": row["section_kind"] or "other",
                    "title": row["section_title"] or row["paper_title"] or "错题",
                    "directions": row["directions"] or "",
                    "passage": row["passage"] or "",
                    "script": row["script"] or "",
                    "choices": json.loads(row["choices_json"] or "[]"),
                    "questions": [question],
                }
            )
    for section in sections:
        section.pop("_key", None)
    level = rows[0]["level"] if len({row["level"] for row in rows}) == 1 else "unknown"
    return {
        "title": "错题重做",
        "level": level,
        "warnings": [],
        "error": None,
        "sections": sections,
    }
