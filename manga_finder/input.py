from __future__ import annotations

import csv
from pathlib import Path

from .models import MangaInput


def read_mihon_csv(path: str | Path) -> list[MangaInput]:
    path = Path(path)
    rows: list[MangaInput] = []

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            title = (row[0] if len(row) > 0 else "").strip()
            author = (row[1] if len(row) > 1 else "").strip()
            artist = (row[2] if len(row) > 2 else "").strip()
            if not title:
                continue
            rows.append(MangaInput(title=title, author=author, artist=artist))

    return rows
