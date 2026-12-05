"""Local data locations."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    return Path(os.environ.get("CET_DATA_DIR", ROOT / "data")).expanduser()


def vocab_dir() -> Path:
    return data_dir() / "vocab"


def default_vocab_path() -> Path:
    override = os.environ.get("CET_DEFAULT_VOCAB")
    if override:
        return Path(override).expanduser()
    return vocab_dir() / "default.csv"


def custom_vocab_path() -> Path:
    return vocab_dir() / "custom.csv"


def seed_dir() -> Path:
    return data_dir() / "seed"
