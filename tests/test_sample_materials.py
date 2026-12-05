"""Tests for the original sample exam and the original sample word list."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.parser import parse_document
from app.vocab import rows_from_upload

ROOT = Path(__file__).resolve().parents[1]
EXAM = ROOT / "data" / "seed" / "原创示例-四级布局模拟卷.txt"
VOCAB = ROOT / "data" / "vocab" / "default.csv"
VOCAB_SHA256 = "8b4855a480976fdf4ec0003322a5769adef3dc2e69ea5e8fbfeff34391c82dd9"
VOCAB_ROWS = 14180

EXPECTED = {
    "1": "B",
    "2": "C",
    "3": "D",
    "4": "B",
    "5": "A",
    "6": "C",
    "7": "B",
    "8": "D",
    "26": "A",
    "27": "B",
    "28": "C",
    "29": "D",
    "30": "E",
    "31": "F",
    "32": "G",
    "33": "H",
    "34": "I",
    "35": "J",
    "36": "B",
    "37": "C",
    "38": "A",
    "39": "E",
    "40": "D",
    "41": "G",
    "42": "F",
    "46": "B",
    "47": "C",
    "48": "D",
    "49": "B",
    "50": "A",
    "51": "B",
    "52": "C",
}

def _joined(*parts: str) -> str:
    """Keep the denylist from storing a banned name as one contiguous string."""
    return "".join(parts)


# Names and files that must not ship as content. Parser watermark hooks stay in app/parser.py.
BANNED = (
    _joined("瑞", "斯拜"),
    _joined("石", "雷鹏"),
    _joined("梁", "伟"),
    _joined("邹", "老师"),
    _joined("新", "东方"),
    _joined("有道", "考神"),
    _joined("夕由", "英语"),
    _joined("四六级资料", "词频表"),
    _joined("cet-pdf-text", ".zip"),
    _joined("中国文化", "概况"),
    _joined("keystore", ".txt"),
)
PARSER_ONLY = {_joined("瑞", "斯拜")}
GITIGNORE_ONLY = {_joined("keystore", ".txt")}


def _load_exam():
    text = EXAM.read_text(encoding="utf-8")
    return parse_document(text, EXAM.name)


def test_sample_exam_parses_as_original_cet4_layout():
    doc = _load_exam()
    assert doc["error"] is None
    assert doc["level"] == "cet4"
    assert doc["title"] == "原创示例：四级布局模拟卷"
    assert "原创" in EXAM.read_text(encoding="utf-8")
    assert "培训机构无关" in EXAM.read_text(encoding="utf-8")

    kinds = [section["kind"] for section in doc["sections"]]
    assert kinds.count("writing") == 1
    assert kinds.count("listening") == 3
    assert kinds.count("banked_cloze") == 1
    assert kinds.count("matching") == 1
    assert kinds.count("reading") == 2
    assert kinds.count("translation") == 1
    assert "other" not in kinds

    by_number = {}
    for section in doc["sections"]:
        for question in section["questions"]:
            if question["number"]:
                by_number[question["number"]] = question
    assert set(by_number) == set(EXPECTED)
    for number, letter in EXPECTED.items():
        assert by_number[number]["answer"] == letter, number

    bank = next(section for section in doc["sections"] if section["kind"] == "banked_cloze")
    assert [item["key"] for item in bank["choices"]] == list("ABCDEFGHIJKLMNO")
    assert all(question["qtype"] == "banked" for question in bank["questions"])

    matching = next(section for section in doc["sections"] if section["kind"] == "matching")
    assert [item["key"] for item in matching["choices"]] == list("ABCDEFGH")
    assert all(question["qtype"] == "matching" for question in matching["questions"])

    listening = [section for section in doc["sections"] if section["kind"] == "listening"]
    assert "free repair hour" in listening[0]["script"]
    assert "blank notebook" in listening[1]["script"]
    assert "reading hour" in listening[2]["script"]

    writing = next(section for section in doc["sections"] if section["kind"] == "writing")
    model = writing["questions"][0]["model_answer"]
    assert "repair desk" in model
    assert "form a habit" in model
    assert 120 <= len(model.split()) <= 180

    translation = next(section for section in doc["sections"] if section["kind"] == "translation")
    translated = translation["questions"][0]["model_answer"]
    assert "mint" in translated and "scallions" in translated
    assert "薄荷" in translation["passage"]


def test_builtin_word_list_is_the_frequency_table():
    data = VOCAB.read_bytes()
    assert hashlib.sha256(data).hexdigest() == VOCAB_SHA256
    assert data.startswith(b"\xef\xbb\xbf")
    rows = rows_from_upload(VOCAB.name, data)
    by_word = {row["word"]: row for row in rows}
    assert len(rows) == VOCAB_ROWS
    assert len(by_word) == VOCAB_ROWS
    for needed in ("bicycle", "repair", "notebook", "student", "word"):
        assert needed in by_word
    assert by_word["bicycle"]["definition"]
    assert by_word["word"]["count"] == 172
    assert by_word["word"]["rank"] == 152
    assert "出现次数" in data.decode("utf-8-sig").splitlines()[0]


def test_launch_imports_sample_and_sections_submit(tmp_path, monkeypatch):
    data = tmp_path / "data"
    shutil.copytree(ROOT / "data" / "seed", data / "seed")
    shutil.copytree(ROOT / "data" / "vocab", data / "vocab")
    monkeypatch.setenv("CET_DATA_DIR", str(data))
    monkeypatch.setenv("CET_AUTOSCAN", "1")
    monkeypatch.setenv("CET_SCAN_UPLOADS", "0")

    from app.main import app

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] == "true"

        home = client.get("/api/home").json()
        assert home["vocab"]["ready"] is True
        assert home["vocab"]["count"] == VOCAB_ROWS
        assert home["vocab"]["filename"] == "default.csv"
        assert home["vocab"]["source"] == "builtin"
        assert home["unparsed"] == []
        assert len(home["papers"]) == 1
        paper = home["papers"][0]
        assert paper["level"] == "cet4"
        assert paper["title"] == "原创示例：四级布局模拟卷"
        assert paper["objective"] == len(EXPECTED)
        assert paper["keyed"] == len(EXPECTED)

        again = client.post("/api/scan").json()
        assert again["added"] == []
        assert again["failed"] == []

        detail = client.get(f"/api/papers/{paper['id']}?mode=edit").json()
        listening_ids = []
        writing_id = None
        for section in detail["sections"]:
            for question in section["questions"]:
                if section["kind"] == "listening":
                    listening_ids.append(question)
                if question["qtype"] == "writing":
                    writing_id = question["id"]
        assert writing_id
        answers = {}
        for question in listening_ids:
            letter = question["answer"]
            if question["number"] == "1":
                letter = "A" if letter != "A" else "B"
            answers[question["id"]] = letter
        submitted = client.post(
            f"/api/papers/{paper['id']}/groups/listening/submit",
            json={"answers": answers},
        )
        assert submitted.status_code == 200
        body = submitted.json()
        assert body["total"] == 8
        assert body["correct"] == 7
        assert body["wrong"] == 1

        wrong = client.get("/api/wrong").json()
        assert len(wrong["items"]) == 1
        assert wrong["items"][0]["number"] == "1"

        written = client.post(
            f"/api/papers/{paper['id']}/groups/writing/submit",
            json={"answers": {writing_id: "A borrowed pump should go back the same day."}},
        )
        assert written.status_code == 200
        essay = written.json()
        assert essay["writing_count"] == 1
        assert essay["total"] == 0
        assert essay["correct"] == 0

        found = client.get("/api/vocab/lookup", params={"q": "bicycle"}).json()
        assert found["items"]
        assert found["items"][0]["word"].lower() == "bicycle"
        assert found["items"][0]["definition"]

        from app.points import study_item

        marked = study_item(stem="The student returned a notebook to the library.")
        lemmas = {point["word"].casefold() for point in marked["points"] if point["kind"] == "word"}
        assert "student" in lemmas
        assert "library" in lemmas


def test_tree_does_not_ship_private_or_published_materials():
    hits: list[str] = []
    db_files: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", ".venv", "venv", "__pycache__", ".pytest_cache"} for part in path.parts):
            continue
        relative = path.relative_to(ROOT).as_posix()
        if path.suffix == ".db" or path.name.startswith("cet.db"):
            db_files.append(relative)
        blob = path.read_bytes()
        for needle in BANNED:
            if needle.encode("utf-8") not in blob:
                continue
            if needle in PARSER_ONLY and relative == "app/parser.py":
                continue
            if needle in GITIGNORE_ONLY and relative == ".gitignore":
                continue
            hits.append(f"{relative}: {needle}")
    assert hits == []
    assert db_files == []


@pytest.mark.parametrize(
    "needle",
    [
        _joined("瑞", "斯拜"),
        _joined("石", "雷鹏"),
        _joined("新", "东方"),
        _joined("有道", "考神"),
        _joined("夕", "由"),
        _joined("四六级资料", "词频表"),
        _joined("cet-pdf-text"),
    ],
)
def test_sample_files_do_not_name_published_sources(needle: str):
    blob = EXAM.read_text(encoding="utf-8") + VOCAB.read_text(encoding="utf-8")
    assert needle not in blob
