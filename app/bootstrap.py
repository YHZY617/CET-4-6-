"""Copy the shipped database and seed into a writable data directory.

The live database is left in place once the user has started answering,
so a later launch does not wipe the wrong-question notebook.
"""

from __future__ import annotations

import shutil
from pathlib import Path


def prepare_bundled_data(files_dir: Path, bundle_dir: Path) -> None:
    files = Path(files_dir)
    bundle = Path(bundle_dir)
    files.mkdir(parents=True, exist_ok=True)

    db_src = bundle / "cet.db"
    db_dest = files / "cet.db"
    if not db_dest.exists():
        if not db_src.is_file():
            raise FileNotFoundError("安装包里没有题库数据库。")
        shutil.copy2(db_src, db_dest)

    seed_src = bundle / "seed"
    seed_dest = files / "seed"
    seed_dest.mkdir(parents=True, exist_ok=True)
    if seed_src.is_dir():
        for src in seed_src.iterdir():
            if not src.is_file() or src.name.startswith("."):
                continue
            dest = seed_dest / src.name
            if (not dest.exists()) or dest.stat().st_size != src.stat().st_size:
                shutil.copy2(src, dest)

    vocab_src = bundle / "vocab" / "default.csv"
    vocab_dest = files / "vocab" / "default.csv"
    vocab_dest.parent.mkdir(parents=True, exist_ok=True)
    if vocab_src.is_file() and not vocab_dest.exists():
        shutil.copy2(vocab_src, vocab_dest)
