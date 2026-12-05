"""Mark words that exist in the frequency table. No answer is inferred here."""

from __future__ import annotations

import re
from typing import Any

from app.vocab import INDEX, Entry

TOKEN = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")

# Function words stay unmarked unless the reader asks to show common words.
# A study list that ranks them in the top band would otherwise underline every line.
STOPWORDS = {
    "the", "and", "that", "this", "with", "from", "have", "were", "been",
    "being", "into", "than", "then", "them", "they", "their", "there", "here",
    "what", "which", "when", "where", "your", "about", "would", "could", "should",
    "because", "while", "where", "after", "before", "also", "very", "just",
    "some", "such", "only", "other", "more", "most", "much", "many", "will",
    "shall", "must", "may", "might", "does", "did", "doing", "have", "has",
    "had", "are", "was", "were", "you", "she", "his", "her", "its", "our",
    "not", "but", "for", "are", "can",
}


def annotate_text(text: str, include_common: bool = False) -> dict[str, Any]:
    if not text:
        return {"entries": {}, "spans": []}
    spans: list[dict[str, Any]] = []
    entries: dict[str, dict[str, Any]] = {}
    for match in TOKEN.finditer(text):
        surface = match.group(0)
        if len(surface) < 3:
            continue
        entry, lemma = INDEX.lookup(surface)
        if entry is None or lemma is None:
            continue
        if not include_common and _too_common(entry, lemma):
            continue
        if lemma not in entries:
            entries[lemma] = entry.as_dict()
        spans.append(
            {
                "start": match.start(),
                "end": match.end(),
                "key": lemma,
                "surface": surface,
            }
        )
    return {"entries": entries, "spans": spans}


def annotate_many(texts: dict[str, str], include_common: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in list(texts.items())[:40]:
        out[str(key)[:80]] = annotate_text(str(value or "")[:100_000], include_common)
    return out


def _too_common(entry: Entry, lemma: str) -> bool:
    if lemma in STOPWORDS and (entry.rank is None or entry.rank <= 1500):
        return True
    if entry.rank is not None and entry.rank <= 400:
        return True
    return False
