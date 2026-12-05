"""Mark words and collocations that are both in the wrong item and in the frequency table.

Nothing here is inferred. A point is kept only when the surface text appears in
the item and the gloss, rank, and phrase come from a table row.
"""

from __future__ import annotations

import re
from typing import Any

from app.annotate import STOPWORDS, TOKEN
from app.vocab import INDEX, Entry

# Rank 1 is the most frequent word in the bundled table. The core exam list
# sits well inside the first several thousand ranks; function words are skipped
# separately so "the" is not treated as a knowledge point.
HIGH_FREQ_RANK = 5000
WORD_LIMIT = 24
PHRASE_LIMIT = 12
PHRASE_LINE = re.compile(r"^(.+?)[：:](.+)$")
SUMMARY_WORD_LIMIT = 80
SUMMARY_PHRASE_LIMIT = 40


def study_item(
    stem: str = "",
    passage: str = "",
    script: str = "",
    options: list[Any] | None = None,
) -> dict[str, Any]:
    option_rows = [_option(item) for item in options or []]
    fields = {
        "stem": stem or "",
        "passage": passage or "",
        "script": script or "",
    }
    combined = "\n".join([*fields.values(), *[text for _key, text in option_rows]])
    words = _words_in(combined)
    phrases = _phrases_in(combined)
    selected_words = words[:WORD_LIMIT]
    selected_phrases = phrases[:PHRASE_LIMIT]
    lemmas = {item["lemma"] for item in selected_words}
    phrase_keys = {item["word"].casefold() for item in selected_phrases}
    points = [
        {
            "kind": "word",
            "word": item["word"],
            "rank": item["rank"],
            "count": item["count"],
            "doc_freq": item["doc_freq"],
            "gloss": item["gloss"],
        }
        for item in selected_words
    ] + [
        {
            "kind": "collocation",
            "word": item["word"],
            "rank": item["rank"],
            "count": item["count"],
            "doc_freq": item["doc_freq"],
            "gloss": item["gloss"],
        }
        for item in selected_phrases
    ]
    return {
        "points": points,
        "stem": _field_ann(fields["stem"], lemmas, phrase_keys),
        "passage": _field_ann(fields["passage"], lemmas, phrase_keys),
        "script": _field_ann(fields["script"], lemmas, phrase_keys),
        "options": [
            {"key": key, "text": text, "ann": _field_ann(text, lemmas, phrase_keys)}
            for key, text in option_rows
        ],
    }


def summarize_wrong(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Rank table words by how many of these wrong items contain them.

    ``records`` use the same fields as one wrong item: stem, passage, script, options.
    """
    words: dict[str, dict[str, Any]] = {}
    phrases: dict[str, dict[str, Any]] = {}
    for record in records:
        text = _record_text(record)
        for lemma, info in _word_hits(text).items():
            slot = words.get(lemma)
            if slot is None:
                words[lemma] = {**info, "items": 1}
            else:
                slot["items"] += 1
                slot["hits"] += info["hits"]
        for key, info in _phrase_hits(text).items():
            slot = phrases.get(key)
            if slot is None:
                phrases[key] = {**info, "items": 1}
            else:
                slot["items"] += 1
                slot["hits"] += info["hits"]
    ranked_words = _rank_summary(words.values(), "word")
    ranked_phrases = _rank_summary(phrases.values(), "collocation")
    return {
        "item_count": len(records),
        "word_total": len(ranked_words),
        "collocation_total": len(ranked_phrases),
        "words": ranked_words[:SUMMARY_WORD_LIMIT],
        "collocations": ranked_phrases[:SUMMARY_PHRASE_LIMIT],
    }


def _record_text(record: dict[str, Any]) -> str:
    parts = [record.get("stem") or "", record.get("passage") or "", record.get("script") or ""]
    for item in record.get("options") or []:
        _key, text = _option(item)
        parts.append(text)
    return "\n".join(parts)


def _word_hits(text: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for match in TOKEN.finditer(text or ""):
        surface = match.group(0)
        if len(surface) < 3:
            continue
        entry, lemma = INDEX.lookup(surface)
        if entry is None or lemma is None or lemma in STOPWORDS or not _high_frequency(entry):
            continue
        slot = found.get(lemma)
        if slot is None:
            found[lemma] = {
                "word": entry.display or lemma,
                "rank": entry.rank,
                "count": entry.count,
                "doc_freq": entry.doc_freq,
                "gloss": _short(entry.definition),
                "hits": 1,
            }
        else:
            slot["hits"] += 1
    return found


def _phrase_hits(text: str) -> dict[str, dict[str, Any]]:
    if not text or not text.strip():
        return {}
    folded_tokens = {match.group(0).casefold() for match in TOKEN.finditer(text)}
    found: dict[str, dict[str, Any]] = {}
    for entry in INDEX.by_word.values():
        for phrase, gloss in _split_phrases(entry.collocations):
            key = phrase.casefold()
            first = key.split()[0]
            if first not in folded_tokens:
                continue
            pattern = re.compile(r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])", re.IGNORECASE)
            hits = len(pattern.findall(text))
            if not hits:
                continue
            slot = found.get(key)
            if slot is None:
                found[key] = {
                    "word": phrase,
                    "rank": entry.rank,
                    "count": entry.count,
                    "doc_freq": entry.doc_freq,
                    "gloss": _short(gloss),
                    "hits": hits,
                }
            else:
                slot["hits"] += hits
    return found


def _rank_summary(rows: Any, kind: str) -> list[dict[str, Any]]:
    ranked = []
    for row in rows:
        ranked.append(
            {
                "kind": kind,
                "word": row["word"],
                "rank": row["rank"],
                "count": row["count"],
                "doc_freq": row["doc_freq"],
                "gloss": row["gloss"],
                "items": row["items"],
                "hits": row["hits"],
            }
        )
    ranked.sort(key=lambda item: (-item["items"], -item["hits"], item["rank"] is None, item["rank"] or 10**9, item["word"]))
    return ranked


def _option(item: Any) -> tuple[str, str]:
    if isinstance(item, dict):
        return str(item.get("key") or ""), str(item.get("text") or "")
    return "", str(item or "")


def _words_in(text: str) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for match in TOKEN.finditer(text or ""):
        surface = match.group(0)
        if len(surface) < 3:
            continue
        entry, lemma = INDEX.lookup(surface)
        if entry is None or lemma is None or lemma in STOPWORDS:
            continue
        if not _high_frequency(entry):
            continue
        if lemma in found:
            continue
        found[lemma] = {
            "lemma": lemma,
            "word": entry.display or lemma,
            "rank": entry.rank,
            "count": entry.count,
            "doc_freq": entry.doc_freq,
            "gloss": _short(entry.definition),
        }
    return sorted(found.values(), key=lambda item: (item["rank"] is None, item["rank"] or 10**9, item["word"]))


def _phrases_in(text: str) -> list[dict[str, Any]]:
    if not text or not text.strip():
        return []
    folded_tokens = {match.group(0).casefold() for match in TOKEN.finditer(text)}
    found: dict[str, dict[str, Any]] = {}
    for entry in INDEX.by_word.values():
        for phrase, gloss in _split_phrases(entry.collocations):
            key = phrase.casefold()
            if key in found:
                continue
            first = key.split()[0]
            if first not in folded_tokens:
                continue
            if not _phrase_in(text, phrase):
                continue
            found[key] = {
                "word": phrase,
                "rank": entry.rank,
                "count": entry.count,
                "doc_freq": entry.doc_freq,
                "gloss": _short(gloss),
            }
    return sorted(found.values(), key=lambda item: (item["rank"] is None, item["rank"] or 10**9, item["word"]))


def _high_frequency(entry: Entry) -> bool:
    if entry.rank is None:
        return False
    return 1 <= entry.rank <= HIGH_FREQ_RANK


def _split_phrases(text: str) -> list[tuple[str, str]]:
    phrases: list[tuple[str, str]] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        matched = PHRASE_LINE.match(line)
        if not matched:
            continue
        phrase = matched.group(1).strip()
        gloss = matched.group(2).strip()
        if " " not in phrase and "-" not in phrase:
            continue
        if not re.search(r"[A-Za-z]", phrase):
            continue
        phrases.append((phrase, gloss))
    return phrases


def _phrase_in(text: str, phrase: str) -> bool:
    pattern = re.compile(r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])", re.IGNORECASE)
    return pattern.search(text) is not None


def _field_ann(text: str, lemmas: set[str], phrases: set[str]) -> dict[str, Any]:
    if not text:
        return {"entries": {}, "spans": []}
    entries: dict[str, dict[str, Any]] = {}
    spans: list[dict[str, Any]] = []
    for match in TOKEN.finditer(text):
        surface = match.group(0)
        entry, lemma = INDEX.lookup(surface)
        if entry is None or lemma is None or lemma not in lemmas:
            continue
        entries[lemma] = _entry_card(entry.display or lemma, entry.rank, entry.count, entry.doc_freq, _short(entry.definition))
        spans.append({"start": match.start(), "end": match.end(), "key": lemma, "surface": surface})
    for entry in INDEX.by_word.values():
        for phrase, gloss in _split_phrases(entry.collocations):
            if phrase.casefold() not in phrases:
                continue
            pattern = re.compile(r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])", re.IGNORECASE)
            key = "c:" + phrase.casefold()
            for match in pattern.finditer(text):
                entries[key] = _entry_card(phrase, entry.rank, entry.count, entry.doc_freq, _short(gloss))
                spans.append(
                    {"start": match.start(), "end": match.end(), "key": key, "surface": match.group(0)}
                )
    spans.sort(key=lambda item: (item["start"], -(item["end"] - item["start"])))
    return {"entries": entries, "spans": spans}


def _entry_card(word: str, rank: int | None, count: int | None, doc_freq: int | None, gloss: str) -> dict[str, Any]:
    return {
        "word": word,
        "rank": rank,
        "count": count,
        "doc_freq": doc_freq,
        "definition": gloss,
        "collocations": "",
    }


def _short(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    piece = re.split(r"[；;]", cleaned, maxsplit=1)[0].strip()
    if len(piece) > 48:
        return piece[:48].rstrip() + "…"
    return piece
