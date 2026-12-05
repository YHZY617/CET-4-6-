"""Split extracted exam text into sections and questions.

Answers are copied only from an answer key printed in the file, or from a
paired key file. Missing keys stay blank.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

KINDS = (
    "writing",
    "listening",
    "banked_cloze",
    "matching",
    "reading",
    "cloze",
    "translation",
    "other",
)
QTYPES = ("single", "fill", "banked", "matching", "writing", "translation")

_BOUNDARY = re.compile(
    r"^(?:"
    r"Part\s+[IVXLC\d]+\b|"
    r"Section\s+[A-D]\b|"
    r"Passage\s+(?:One|Two|Three|[123])\b|"
    r"第[一二三四五六]部分|"
    r"Directions\b|"
    r"Questions?\s+\d|"
    r"\[\s*[A-H]\s*\]|"
    r"\d{1,3}\s*[\.、\)]|"
    r"[A-O]\s*[\.、\)]|"
    r"参考答案|答案与解析|答案解析|写作范文|作文范文|参考范文|参考译文|听力原文|录音稿"
    r")",
    re.I,
)
_STANDALONE = re.compile(
    r"^(?:"
    r"Part\s+[IVXLC\d]+\b|"
    r"Section\s+[A-D]\b|"
    r"Passage\s+(?:One|Two|Three|[123])\b|"
    r"第[一二三四五六]部分|"
    r"Questions?\s+\d|"
    r"参考答案|答案与解析|答案解析|【答案】|"
    r"写作范文|作文范文|参考范文|【范文】|"
    r"参考译文|翻译参考|【译文】|"
    r"听力原文|录音稿"
    r")",
    re.I,
)
_SPLIT = re.compile(
    r"(?m)^(?:"
    r"Part\s+[IVXLC\d]+\b[^\n]{0,100}|"
    r"Section\s+[A-D]\b[^\n]{0,100}|"
    r"Passage\s+(?:One|Two|Three|[123])\b[^\n]{0,80}|"
    r"第[一二三四五六]部分[^\n]{0,40}|"
    r"(?:写作|听力理解|阅读理解|翻译|选词填空|长篇阅读|仔细阅读|完形填空)\s*"
    r"$)"
)
_KEY_HEAD = re.compile(r"(?m)^(?:参考答案|答案与解析|答案解析|【答案】|听力答案)\s*$")
_Q_START = re.compile(r"^(?P<num>\d{1,3})\s*[\.、\)]\s*(?P<rest>.*)$")
_OPT = re.compile(r"^(?P<key>[A-Oa-o])\s*[\.、\)]\s*(?P<rest>.*)$")
_INLINE = re.compile(r"(?:(?<=^)|(?<=\s))([A-Da-d])\s*[\.、\)]\s*")
_BLANK = re.compile(r"_{2,}\s*(\d{1,3})\s*_{0,}|[（(]\s*(\d{1,3})\s*[)）]")
_RANGE_LINE = re.compile(
    r"^(\d{1,3})\s*[-–~到至]+\s*(\d{1,3})\s*[:：]?\s*([A-Oa-o](?:\s*[A-Oa-o])*)\s*$"
)
_ANS_LINE = re.compile(
    r"^(?P<num>\d{1,3})\s*[\.、\)]\s*(?P<ans>[A-Oa-o])(?!\s*[\.、\)])\s*(?P<rest>.*)$"
)
_MODEL_HEAD = re.compile(
    r"(?m)^(?:写作范文|作文范文|参考范文|【范文】|参考译文|翻译参考|【译文】|听力原文|录音稿)\s*$"
)
_BLOCK_END = re.compile(
    r"(?m)^(?:写作范文|作文范文|参考范文|【范文】|Writing Reference|参考译文|翻译参考|【译文】|"
    r"Translation Reference|听力原文|录音稿|Listening Transcript|参考答案|答案与解析|"
    r"Part\s+\S|Section\s+[A-D]\b|Objective Answer Key)\s*$"
)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def parse_document(text: str, filename: str = "") -> dict[str, Any]:
    raw = text or ""
    norm = normalize_text(raw)
    if len(re.sub(r"\s+", "", norm)) < 40:
        return _empty_doc(
            filename,
            norm,
            "几乎没有文字。这份文件可能是扫描件，或是空文档。请换一份可以复制文字的 PDF 或 Word。",
            ["提取到的文字很少。"],
        )
    packed = parse_packed_prompts(norm, filename, raw)
    if packed is not None:
        return packed
    body, key_text = split_key_section(norm)
    body = unwrap_lines(body)
    warnings: list[str] = []
    material = parse_key_material(key_text) if key_text else None
    if material and material["answers"]:
        warnings.append("文末有答案区，已按题号填入能对上的答案。对不上的留空，没有编造。")
    sections: list[dict[str, Any]] = []
    part_kind: str | None = None
    for heading, chunk in split_chunks(body):
        detected = part_kind_from_heading(heading)
        if detected:
            part_kind = detected
        section = build_section(heading, chunk, part_kind)
        if section is None or _useless(section):
            continue
        for note in section.pop("notes", []):
            warnings.append(f"{section['title']}：{note}")
        sections.append(section)
    _disambiguate_titles(sections)
    paper: dict[str, Any] = {
        "title": guess_title(filename, norm),
        "level": detect_level(filename, norm),
        "warnings": warnings,
        "error": None,
        "sections": sections,
        "raw_text": raw,
    }
    if material:
        paper["warnings"].extend(apply_key_material(paper, material))
    question_count = sum(len(s["questions"]) for s in sections)
    writable = any(s["kind"] in {"writing", "translation"} and s["questions"] for s in sections)
    if question_count == 0 and not writable:
        paper["error"] = "没有识别出题目。下面是提取出的文字，可以对照着改，或手工添加题目。"
        if not sections:
            paper["sections"] = [
                _section("other", "未拆分的原文", "", body[:100_000], [], [])
            ]
    return paper


def parse_packed_prompts(text: str, filename: str, raw: str) -> dict[str, Any] | None:
    """Writing/translation prediction booklets: several prompts, each with its own sample."""
    if text.count("【中文原文】") >= 2 and text.count("【英文译文】") >= 1:
        return _translation_pack(text, filename, raw)
    if len(re.findall(r"(?m)^(?:四级|六级)预测作文", text)) >= 2 and "Directions" in text:
        return _essay_pack(text, filename, raw)
    return None


def _translation_pack(text: str, filename: str, raw: str) -> dict[str, Any] | None:
    parts = re.split(r"(?m)(?=^【中文原文】\s*$)", text)
    sections: list[dict[str, Any]] = []
    for index, part in enumerate(parts[1:], 1):
        body = re.sub(r"^【中文原文】\s*", "", part.strip())
        chinese, _, english = body.partition("【英文译文】")
        english = re.split(r"(?m)^(?:【中文原文】|我是瑞斯拜)", english)[0]
        title = _nearby_title(parts[index - 1], f"翻译 {index}")
        question = _open_question("translation")
        question["model_answer"] = _trim_model(english)
        sections.append(
            _section("translation", title, "", chinese.strip()[:20000], [], [question])
        )
    if not sections:
        return None
    return _packed_paper(filename, text, raw, sections, "按「中文原文 / 英文译文」拆成的翻译预测。")


def _essay_pack(text: str, filename: str, raw: str) -> dict[str, Any] | None:
    parts = re.split(r"(?m)(?=^(?:四级|六级)预测作文)", text)
    sections: list[dict[str, Any]] = []
    for index, part in enumerate(parts, 1):
        if "Directions" not in part and "directions" not in part.lower():
            continue
        title = _nearby_title(part.split("Directions")[0], f"写作 {index}")
        model = ""
        prompt = part
        marker = re.search(r"(?m)^模板范文\s*$", part)
        if marker:
            prompt = part[: marker.start()]
            model = _trim_model(part[marker.end() :])
        directions = ""
        direction_match = re.search(r"(?is)(Directions:.*)", prompt)
        if direction_match:
            directions = direction_match.group(1).strip()
        question = _open_question("writing")
        question["model_answer"] = model
        sections.append(_section("writing", title, directions[:8000], "", [], [question]))
    if len(sections) < 2:
        return None
    return _packed_paper(filename, text, raw, sections, "按预测作文拆成的写作题，范文只取材料里写明的部分。")


def _nearby_title(preface: str, fallback: str) -> str:
    lines = [line.strip(" []") for line in preface.splitlines() if line.strip()]
    for line in reversed(lines):
        if "我是瑞斯拜" in line or line.startswith("20") and "年" in line:
            continue
        if len(line) <= 40:
            return line[:40]
    return fallback


def _trim_model(text: str) -> str:
    kept: list[str] = []
    for line in text.splitlines():
        if len(re.findall(r"[\u4e00-\u9fff]", line)) >= 10 and len(kept) >= 2:
            break
        if re.match(r"^(?:四级|六级)预测作文", line) and kept:
            break
        kept.append(line)
    return "\n".join(kept).strip()[:20000]


def _packed_paper(
    filename: str, text: str, raw: str, sections: list[dict[str, Any]], note: str
) -> dict[str, Any]:
    _disambiguate_titles(sections)
    return {
        "title": guess_title(filename, text),
        "level": detect_level(filename, text),
        "warnings": [note],
        "error": None,
        "sections": sections,
        "raw_text": raw,
    }


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u3000", " ")
    text = text.replace("．", ".")
    # Only option markers and blank numbers, so a title like "试题（一）" stays intact.
    text = re.sub(r"(?<=[A-Oa-o0-9])）", ")", text)
    text = re.sub(r"（(?=\s*[A-Oa-o0-9])", "(", text)
    text = re.sub(r"(?m)^.*(?:我是瑞斯拜|哔哩哔哩@我是瑞斯拜).*$", "", text)
    text = re.sub(r"(?m)^瑞斯拜(?:四级|六级|CET-[46])?模考答案\s*$", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def unwrap_lines(text: str) -> str:
    """Join wrapped PDF lines. Headings, questions and options stay separate."""
    out: list[str] = []
    buf = ""

    def flush() -> None:
        nonlocal buf
        if buf:
            out.append(buf)
            buf = ""

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            flush()
            if out and out[-1] != "":
                out.append("")
            continue
        if not buf:
            buf = line
            continue
        if _BOUNDARY.match(line) or _is_standalone(buf):
            flush()
            buf = line
            continue
        if buf.endswith("-") and re.match(r"[a-z]", line):
            buf = buf[:-1] + line
        else:
            buf += " " + line
    flush()
    cleaned: list[str] = []
    for line in out:
        if line == "" and (not cleaned or cleaned[-1] == ""):
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _is_standalone(line: str) -> bool:
    text = line.strip()
    if re.fullmatch(r"(?:写作|听力理解|阅读理解|翻译|选词填空|长篇阅读|仔细阅读|完形填空)", text):
        return True
    if text.lower().startswith("directions"):
        return False
    return bool(_STANDALONE.match(text))


def split_key_section(text: str) -> tuple[str, str]:
    for match in _KEY_HEAD.finditer(text):
        if match.start() >= max(80, int(len(text) * 0.15)):
            return text[: match.start()].strip(), text[match.start() :].strip()
    return text, ""


def split_chunks(text: str) -> list[tuple[str, str]]:
    matches = list(_SPLIT.finditer(text))
    if not matches:
        return [("", text.strip())] if text.strip() else []
    chunks: list[tuple[str, str]] = []
    preface = text[: matches[0].start()].strip()
    if preface:
        chunks.append(("", preface))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        chunks.append((match.group(0).strip(), text[match.end() : end].strip()))
    return chunks


def part_kind_from_heading(heading: str) -> str | None:
    heading = heading.strip()
    if not heading:
        return None
    is_part = bool(re.match(r"(?i)part\s+|第[一二三四五六]部分", heading)) or bool(
        re.fullmatch(r"写作|听力理解|阅读理解|翻译", heading)
    )
    if not is_part:
        return None
    if re.search(r"(?i)writ|写作|作文", heading) and "阅读" not in heading:
        return "writing"
    if re.search(r"(?i)listen|听力", heading):
        return "listening"
    if re.search(r"(?i)translat|翻译", heading):
        return "translation"
    if re.search(r"(?i)read|阅读", heading):
        return "reading"
    return None


def build_section(heading: str, body: str, part_kind: str | None) -> dict[str, Any] | None:
    if not heading and not body:
        return None
    kind = classify(heading, body, part_kind)
    lines = [line for line in body.split("\n")]
    directions, rest = split_preface(lines)
    questions, pre_lines = parse_question_lines(rest)
    distributed = distribute_option_groups(questions)
    if distributed:
        notes_holder = ["选项是按题号顺序分到各题上的。若某题少了选项，请在核对里改。"]
    else:
        notes_holder = []
    questions, stuck_bank = detach_trailing_bank(questions)
    passage = "\n".join(pre_lines).strip()
    passage, leading_bank = peel_leading_bank(passage)
    passage, bank = extract_word_bank(passage)
    if leading_bank and not bank:
        bank = leading_bank
    if stuck_bank and not bank:
        bank = stuck_bank
    choices = paragraph_choices(passage)
    notes: list[str] = notes_holder
    if bank and not any(q["options"] for q in questions):
        kind = "banked_cloze"
    elif choices and questions and all(not q["options"] for q in questions):
        kind = "matching"
    elif kind == "other" and re.search(r"you (?:have just heard|will hear)|听力", heading + "\n" + body[:500], re.I):
        kind = "listening"

    if kind == "banked_cloze":
        numbers = blank_numbers(passage) or question_range(heading, "\n".join(directions), passage[:400]) or []
        if numbers and not any(q["options"] for q in questions):
            questions = [_banked_question(passage, number) for number in numbers]
        elif not numbers and not questions:
            notes.append("像是选词填空，但没有找到空格编号。")
        if not bank:
            notes.append("没有识别出 A 到 O 的词库，可以在这里补上。")
        for question in questions:
            if not question["options"]:
                question["qtype"] = "banked"
    elif kind in {"writing", "translation"}:
        if not any(q["qtype"] in {"writing", "translation"} for q in questions) and not any(q["options"] for q in questions):
            questions = [_open_question(kind)]
        else:
            for question in questions:
                if not question["options"]:
                    question["qtype"] = "writing" if kind == "writing" else "translation"
    else:
        if not choices and kind == "matching":
            notes.append("没有看到 [A] 这样的段落标记，匹配题先按 A–G 给选项。")
            choices = [{"key": chr(ord("A") + i), "text": ""} for i in range(7)]
        for question in questions:
            if question["options"]:
                question["qtype"] = "single"
            elif kind == "matching" or choices:
                question["qtype"] = "matching"
                kind = "matching" if kind in {"other", "reading", "matching"} else kind
            elif re.search(r"_{3,}", question["stem"]):
                question["qtype"] = "fill"
            else:
                question["qtype"] = "fill" if not question["stem"] else "single"

    if kind == "matching" and not choices:
        choices = [{"key": chr(ord("A") + i), "text": ""} for i in range(7)]
        notes.append("没有看到 [A] 这样的段落标记，匹配题先按 A–G 给选项。")

    title = _section_title(kind, heading)
    section = _section(kind, title, "\n".join(directions).strip(), passage, choices if kind in {"banked_cloze", "matching"} else [], questions)
    if kind == "banked_cloze":
        section["choices"] = bank
    section["notes"] = notes
    return section


def classify(heading: str, body: str, part_kind: str | None) -> str:
    blob = f"{heading}\n{body[:700]}"
    if re.search(r"(?i)translat|翻译", heading) and "阅读" not in heading:
        return "translation"
    if re.search(r"(?i)writ|写作|作文", heading) and "阅读" not in heading:
        return "writing"
    if re.search(r"(?i)listen|听力", heading):
        return "listening"
    if re.search(r"(?i)word bank|选词填空|may not use any of the words|ten blanks", blob):
        return "banked_cloze"
    if re.search(r"(?i)paragraph from which|信息匹配|长篇阅读|marked with a letter", blob):
        return "matching"
    if re.search(r"完形", blob):
        return "cloze"
    if part_kind == "listening" and re.match(r"(?i)section\s+", heading):
        return "listening"
    if part_kind == "reading" and re.match(r"(?i)section\s+A", heading):
        return "banked_cloze" if re.search(r"(?i)blank", blob) else "reading"
    if part_kind == "reading" and re.match(r"(?i)section\s+B", heading):
        return "matching"
    if part_kind == "reading" and re.search(r"(?i)section\s+C|passage\s+", heading):
        return "reading"
    if part_kind == "writing":
        return "writing"
    if part_kind == "translation":
        return "translation"
    if part_kind == "listening":
        return "listening"
    if re.search(r"(?i)you have just heard|will hear", blob):
        return "listening"
    if re.search(r"(?i)^passage\s+", heading):
        return "reading"
    return "other"


def split_preface(lines: list[str]) -> tuple[list[str], list[str]]:
    directions: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if re.match(r"(?i)^(directions\b|questions?\s+\d+|for this part\b)", line):
            directions.append(line)
            index += 1
            continue
        break
    return directions, lines[index:]


def parse_question_lines(lines: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    questions: list[dict[str, Any]] = []
    pre: list[str] = []
    current: dict[str, Any] | None = None

    def flush() -> None:
        nonlocal current
        if current is not None:
            current["stem"] = _clean_space(current["stem"])
            for option in current["options"]:
                option["text"] = _clean_space(option["text"])
            questions.append(current)
            current = None

    for raw in lines:
        line = raw.strip()
        if not line:
            if current is None:
                pre.append("")
            continue
        qmatch = _Q_START.match(line)
        if qmatch and int(qmatch.group("num")) <= 200 and not line.lower().startswith("questions"):
            flush()
            stem, options = peel_options(qmatch.group("rest"))
            current = _question(qmatch.group("num"), stem, options)
            continue
        if current is not None and _OPT.match(line):
            _append_option_line(current, line)
            continue
        if current is not None:
            if current["options"]:
                current["options"][-1]["text"] = (current["options"][-1]["text"] + " " + line).strip()
            else:
                current["stem"] = (current["stem"] + " " + line).strip()
            continue
        pre.append(raw.strip())
    flush()
    return questions, pre


def peel_options(text: str) -> tuple[str, list[dict[str, str]]]:
    marks = [m for m in _INLINE.finditer(text) if m.start() == 0 or text[m.start() - 1].isspace()]
    if not marks:
        return text.strip(), []
    if marks[0].start() > 0 and marks[0].group(1).upper() != "A" and len(marks) < 2:
        return text.strip(), []
    options = []
    seen: set[str] = set()
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        key = mark.group(1).upper()
        if key in seen:
            break
        seen.add(key)
        options.append({"key": key, "text": text[mark.end() : end].strip()})
    if len(options) == 1 and marks[0].start() > 24:
        return text.strip(), []
    return text[: marks[0].start()].strip(), options


def _append_option_line(question: dict[str, Any], line: str) -> None:
    stem, options = peel_options(line)
    if not options:
        match = _OPT.match(line)
        if not match:
            return
        options = [{"key": match.group("key").upper(), "text": match.group("rest").strip()}]
    if stem and not question["stem"]:
        question["stem"] = stem
    for option in options:
        previous = question["options"][-1] if question["options"] else None
        if previous and previous["key"] == option["key"] and previous["text"] == option["text"]:
            continue
        question["options"].append(option)


def detach_trailing_bank(
    questions: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    if not questions:
        return questions, []
    options = questions[-1]["options"]
    if _looks_like_bank(options) and len(questions[-1]["stem"]) < 40:
        return questions[:-1], options
    return questions, []


def extract_word_bank(passage: str) -> tuple[str, list[dict[str, str]]]:
    lines = passage.split("\n")
    idx = len(lines) - 1
    while idx >= 0 and not lines[idx].strip():
        idx -= 1
    bank_rev: list[dict[str, str]] = []
    while idx >= 0:
        match = _OPT.match(lines[idx].strip())
        if not match:
            break
        text = match.group("rest").strip()
        if len(text) > 30 or len(text.split()) > 4:
            break
        bank_rev.append({"key": match.group("key").upper(), "text": text})
        idx -= 1
    bank = list(reversed(bank_rev))
    if not _looks_like_bank(bank):
        return passage, []
    kept = "\n".join(lines[: idx + 1]).strip()
    return kept, bank


def _looks_like_bank(options: list[dict[str, str]]) -> bool:
    if len(options) < 8 or options[0].get("key") != "A":
        return False
    letters = "".join(option["key"] for option in options)
    expected = "".join(chr(ord("A") + i) for i in range(len(options)))
    if letters != expected:
        return False
    return all(len(option.get("text") or "") <= 30 and len((option.get("text") or "").split()) <= 4 for option in options)


def paragraph_choices(passage: str) -> list[dict[str, str]]:
    bracket = _paragraph_pairs(re.split(r"(?m)^\[([A-H])\]\s*", passage))
    if len(bracket) >= 2:
        return bracket
    dotted = _paragraph_pairs(re.split(r"(?m)^([A-L])\.\s+", passage))
    long_ones = [item for item in dotted if len(item["text"]) >= 80]
    if len(dotted) >= 4 and len(long_ones) >= 4:
        return dotted
    return []


def _paragraph_pairs(parts: list[str]) -> list[dict[str, str]]:
    if len(parts) < 3:
        return []
    choices: list[dict[str, str]] = []
    pairs = iter(parts[1:])
    for key, body in zip(pairs, pairs):
        snippet = re.sub(r"\s+", " ", body).strip()
        if len(snippet) > 80:
            snippet = snippet[:80] + "…"
        choices.append({"key": key.upper(), "text": snippet})
    return choices


def distribute_option_groups(questions: list[dict[str, Any]]) -> bool:
    """Listening extracts often list question numbers, then a pool of options."""
    if len(questions) < 2:
        return False
    host = questions[-1]
    if host["stem"] or len(host["options"]) < 8:
        return False
    groups = _split_option_groups(host["options"])
    if len(groups) < 2:
        return False
    targets = [question for question in questions if not question["options"] or question is host]
    if len(targets) < 2:
        return False
    copied = [[dict(option) for option in group] for group in groups]
    assigned = 0
    for question, group in zip(targets, copied):
        question["options"] = group
        question["qtype"] = "single"
        assigned += 1
    if assigned < len(targets) and targets[-1] is host:
        host["options"] = []
    return True


def _split_option_groups(options: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    groups: list[list[dict[str, str]]] = []
    current: list[dict[str, str]] = []
    for option in options:
        if option["key"] == "A" and len(current) >= 2:
            groups.append(current)
            current = [option]
        else:
            current.append(option)
    if current:
        groups.append(current)
    return groups


_INLINE_BANK = re.compile(r"(?:(?<=^)|(?<=\s))([A-Oa-o])\s*[\.、\)]\s*")


def peel_leading_bank(passage: str) -> tuple[str, list[dict[str, str]]]:
    lines = passage.split("\n")
    bank: list[dict[str, str]] = []
    used = 0
    leftover = ""
    for line in lines:
        stripped = line.strip()
        if not stripped:
            if bank:
                used += 1
                break
            used += 1
            continue
        expect = "A" if not bank else chr(ord(bank[-1]["key"]) + 1)
        options, remainder = _bank_prefix(stripped, expect)
        if not options:
            break
        bank.extend(options)
        used += 1
        if remainder:
            leftover = remainder
            break
        if len(bank) >= 15:
            break
    if not _looks_like_bank(bank):
        return passage, []
    rest = ([leftover] if leftover else []) + lines[used:]
    return "\n".join(line for line in rest if line).strip(), bank


def _bank_prefix(text: str, expect: str) -> tuple[list[dict[str, str]], str]:
    marks = list(_INLINE_BANK.finditer(text))
    if not marks or marks[0].start() > 2 or marks[0].group(1).upper() != expect:
        return [], ""
    options: list[dict[str, str]] = []
    for index, mark in enumerate(marks):
        key = mark.group(1).upper()
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        body = text[mark.end() : end].strip(" ;；")
        expected = chr(ord(expect) + len(options))
        if key != expected:
            return options, text[mark.start() :].strip()
        words = body.split()
        if len(body) > 30 or len(words) > 3:
            first = words[0] if words else ""
            if first.isalpha() and len(first) <= 20:
                options.append({"key": key, "text": first})
                return options, " ".join(words[1:]).strip()
            return options, text[mark.start() :].strip()
        options.append({"key": key, "text": body})
    return options, ""


def _short_inline_options(text: str) -> list[dict[str, str]]:
    marks = list(_INLINE_BANK.finditer(text))
    if len(marks) < 2 or marks[0].start() > 2:
        return []
    options: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        key = mark.group(1).upper()
        body = text[mark.end() : end].strip(" ;；")
        if key in seen or len(body) > 30 or len(body.split()) > 3:
            return []
        seen.add(key)
        options.append({"key": key, "text": body})
    letters = "".join(option["key"] for option in options)
    start = ord(options[0]["key"])
    expected = "".join(chr(start + i) for i in range(len(options)))
    if letters != expected:
        return []
    return options


def blank_numbers(passage: str) -> list[str]:
    numbers: list[str] = []
    for match in _BLANK.finditer(passage):
        number = next(group for group in match.groups() if group)
        if number not in numbers:
            numbers.append(number)
    return numbers


def question_range(*texts: str) -> list[str] | None:
    blob = "\n".join(texts)
    match = re.search(r"Questions?\s+(\d{1,3})\s*(?:to|and|–|—|-)\s*(\d{1,3})", blob, re.I)
    if not match:
        return None
    start, end = int(match.group(1)), int(match.group(2))
    if not (1 <= start <= end <= 200) or end - start > 25:
        return None
    return [str(number) for number in range(start, end + 1)]


def parse_key_material(text: str) -> dict[str, Any]:
    masked = mask_model_blocks(text or "")
    answers, explanations = extract_answers(masked)
    return {
        "answers": answers,
        "explanations": explanations,
        "writing_model": extract_block(text, r"(?m)^(?:写作范文|作文范文|参考范文|【范文】|Writing Reference)\s*$"),
        "translation_model": extract_block(text, r"(?m)^(?:参考译文|翻译参考|【译文】|Translation Reference)\s*$"),
        "script": extract_block(text, r"(?m)^(?:听力原文|录音稿|Listening Transcript)\s*$"),
    }


_MODEL_LINE = (
    r"写作范文|作文范文|参考范文|【范文】|Writing Reference|"
    r"参考译文|翻译参考|【译文】|Translation Reference|"
    r"听力原文|录音稿|Listening Transcript"
)


def mask_model_blocks(text: str) -> str:
    return re.sub(
        rf"(?ms)^(?:{_MODEL_LINE})\s*$.*?(?=^(?:{_MODEL_LINE}|参考答案|答案与解析|Objective Answer Key)\s*$|\Z)",
        "\n",
        text,
    )


def extract_block(text: str, start_pattern: str) -> str:
    if not text:
        return ""
    match = re.search(start_pattern, text)
    if not match:
        return ""
    rest = text[match.end() :]
    end = _BLOCK_END.search(rest)
    body = rest[: end.start()] if end else rest
    return body.strip()


def extract_answers(text: str) -> tuple[dict[str, str], dict[str, str]]:
    answers: dict[str, str] = {}
    explanations: dict[str, str] = {}
    pending: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        line = re.sub(r"^(?:参考答案|答案|【答案】)\s*[:：]?\s*", "", line)
        if not line:
            continue
        if re.match(r"^(?:解析|详解)\s*[:：]?", line):
            if pending:
                explanations[pending] = re.sub(r"^(?:解析|详解)\s*[:：]?\s*", "", line).strip()
            continue
        ranged = _RANGE_LINE.match(line)
        if ranged:
            start, end = int(ranged.group(1)), int(ranged.group(2))
            letters = re.findall(r"[A-Oa-o]", ranged.group(3))
            if 1 <= start <= end <= 200 and len(letters) == (end - start + 1) and end - start <= 40:
                for number, letter in zip(range(start, end + 1), letters):
                    answers[str(number)] = letter.upper()
                pending = str(end)
            continue
        single = _ANS_LINE.match(line)
        if single and not _looks_like_stem(single.group("rest")):
            number = single.group("num")
            answers[number] = single.group("ans").upper()
            rest = re.sub(r"^(?:解析|详解)\s*[:：]?\s*", "", single.group("rest").strip()).strip()
            if rest:
                explanations[number] = rest
            pending = number
            continue
        pending = None
    for number, letter in _vertical_answers(text).items():
        answers.setdefault(number, letter)
    return answers, explanations


def _vertical_answers(text: str) -> dict[str, str]:
    """Answer sheets that put the number and the letter on separate lines."""
    cut = re.search(r"(?m)^(?:Listening Transcript|听力原文|录音稿)\s*$", text)
    region = text[: cut.start()] if cut else text
    found: dict[str, str] = {}
    pending: str | None = None
    for raw in region.splitlines():
        line = raw.strip()
        if not line or line.lower() in {"answer", "no.", "no", "brief explanation"}:
            continue
        if re.fullmatch(r"\d{1,2}", line):
            number = int(line)
            pending = str(number) if 1 <= number <= 80 else None
            continue
        if pending and re.fullmatch(r"[A-O]", line):
            found.setdefault(pending, line)
            pending = None
            continue
        pending = None
    if len(found) < 5:
        return {}
    return found


def _looks_like_stem(rest: str) -> bool:
    if not rest:
        return False
    if "?" in rest or "？" in rest:
        return True
    return len(re.findall(r"[A-Za-z]{2,}", rest)) >= 2


def apply_key_material(paper: dict[str, Any], material: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    answers: dict[str, str] = material.get("answers") or {}
    explanations: dict[str, str] = material.get("explanations") or {}
    used: set[str] = set()
    matched = 0
    for section in paper["sections"]:
        for question in section["questions"]:
            if question["qtype"] in {"writing", "translation"}:
                continue
            number = str(question.get("number") or "")
            if not number or number not in answers:
                continue
            if number in used:
                warnings.append(f"题号 {number} 出现了不止一次，答案只填给了前面那一道。")
                continue
            used.add(number)
            question["answer"] = answers[number]
            if explanations.get(number):
                question["explanation"] = explanations[number]
            matched += 1
    if answers and matched == 0:
        warnings.append("找到了答案文本，但题号对不上，没有自动填入。")
    elif answers and len(used) < len(answers):
        warnings.append(f"答案里有 {len(answers)} 个题号，对上了 {matched} 道题。没对上的请在预览里补。")
    _attach_model(paper, "writing", material.get("writing_model") or "", "写作范文", warnings)
    _attach_model(paper, "translation", material.get("translation_model") or "", "参考译文", warnings)
    script = (material.get("script") or "").strip()
    if script:
        listening = [section for section in paper["sections"] if section["kind"] == "listening"]
        parts = split_script_parts(script)
        if len(listening) > 1 and len(parts) == len(listening):
            for section, part in zip(listening, parts):
                section["script"] = part
        elif listening:
            listening[0]["script"] = script
            if len(listening) > 1:
                warnings.append("听力原文没有按小节拆开，整段放在第一节听力下面。")
        else:
            warnings.append("有听力原文，但这份卷子里没有听力题，原文留在提取文字里。")
    return warnings


def _attach_model(
    paper: dict[str, Any], kind: str, model: str, label: str, warnings: list[str]
) -> None:
    model = model.strip()
    if not model:
        return
    questions = [
        question
        for section in paper["sections"]
        if section["kind"] == kind
        for question in section["questions"]
    ]
    if len(questions) == 1:
        questions[0]["model_answer"] = model
        return
    if len(questions) > 1:
        warnings.append(f"有不止一道{label}对应的题，没有自动贴上。")


def split_script_parts(script: str) -> list[str]:
    parts = re.split(
        r"(?im)^(?=(?:Section\s+[A-D]\b|News Report\b|Conversation\b|Recording\s+\d+|Passage\s+\d+))",
        script.strip(),
    )
    return [part.strip() for part in parts if part.strip()]


def guess_title(filename: str, text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if len(stripped) <= 80 and re.search(r"四级|六级|CET|模拟|试题|Test|模考", stripped, re.I):
            return stripped
        break
    stem = re.sub(r"\s+", " ", filename.rsplit("/", 1)[-1].rsplit(".", 1)[0]).strip() if filename else ""
    return stem or "未命名练习"


def detect_level(filename: str, text: str) -> str:
    def flags(blob: str) -> tuple[bool, bool]:
        cet4 = bool(re.search(r"四级|CET\s*-?\s*4|Band\s*4", blob, re.I))
        cet6 = bool(re.search(r"六级|CET\s*-?\s*6|Band\s*6", blob, re.I))
        return cet4, cet6

    name4, name6 = flags(filename or "")
    if name4 ^ name6:
        return "cet4" if name4 else "cet6"
    text4, text6 = flags((text or "")[:2000])
    if text4 ^ text6:
        return "cet4" if text4 else "cet6"
    return "unknown"


def _empty_doc(filename: str, text: str, error: str, warnings: list[str]) -> dict[str, Any]:
    return {
        "title": guess_title(filename, text),
        "level": detect_level(filename, text),
        "warnings": warnings,
        "error": error,
        "sections": [],
        "raw_text": text,
    }


def _section(
    kind: str,
    title: str,
    directions: str,
    passage: str,
    choices: list[dict[str, str]],
    questions: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "id": new_id(),
        "kind": kind,
        "title": title,
        "directions": directions,
        "passage": passage,
        "script": "",
        "choices": choices,
        "questions": questions,
    }


def _question(number: str, stem: str, options: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "id": new_id(),
        "number": str(number),
        "qtype": "single" if options else "fill",
        "stem": stem,
        "options": options,
        "answer": "",
        "explanation": "",
        "model_answer": "",
    }


def _open_question(kind: str) -> dict[str, Any]:
    question = _question("", "", [])
    question["qtype"] = "writing" if kind == "writing" else "translation"
    return question


def _banked_question(passage: str, number: str) -> dict[str, Any]:
    question = _question(number, blank_context(passage, number), [])
    question["qtype"] = "banked"
    return question


def blank_context(passage: str, number: str) -> str:
    match = re.search(
        rf"(.{{0,28}})(?:_{{2,}}\s*{re.escape(number)}\s*_{{0,}}|[（(]\s*{re.escape(number)}\s*[)）])(.{{0,28}})",
        passage,
    )
    if not match:
        return f"第 {number} 空"
    snippet = f"{match.group(1)} [{number}] {match.group(2)}"
    snippet = re.sub(r"\s+", " ", snippet).strip()
    return f"…{snippet}…"


def _section_title(kind: str, heading: str) -> str:
    labels = {
        "writing": "写作",
        "listening": "听力",
        "banked_cloze": "选词填空",
        "matching": "信息匹配",
        "reading": "阅读",
        "cloze": "完形填空",
        "translation": "翻译",
        "other": "其他",
    }
    base = labels.get(kind, "其他")
    if re.search(r"(?i)passage|section", heading):
        return f"{base} · {heading.strip()}"
    return base


def _disambiguate_titles(sections: list[dict[str, Any]]) -> None:
    counts: dict[str, int] = {}
    for section in sections:
        counts[section["title"]] = counts.get(section["title"], 0) + 1
    seen: dict[str, int] = {}
    for section in sections:
        title = section["title"]
        if counts[title] > 1:
            seen[title] = seen.get(title, 0) + 1
            section["title"] = f"{title} {seen[title]}"


def _useless(section: dict[str, Any]) -> bool:
    if section["questions"]:
        return False
    text = (section["passage"] + "\n" + section["directions"]).strip()
    if section["kind"] in {"writing", "translation"}:
        return len(text) < 40
    # "Section C" often only introduces the passages that follow it.
    if not section["passage"].strip():
        return True
    return len(text) < 40


def _clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
