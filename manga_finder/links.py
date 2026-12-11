from __future__ import annotations

import csv
from pathlib import Path


def write_links_txt(
    input_path: str | Path,
    output_path: str | Path,
    *,
    column: str = "matched_url",
    dedupe: bool = False,
) -> int:
    input_file = Path(input_path)
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    links: list[str] = []
    seen: set[str] = set()

    with input_file.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("input CSV is missing a header row")
        if column not in reader.fieldnames:
            raise ValueError(f"input CSV does not contain column {column!r}")

        for row in reader:
            link = (row.get(column) or "").strip()
            if not link:
                continue
            if dedupe and link in seen:
                continue
            seen.add(link)
            links.append(link)

    with output_file.open("w", encoding="utf-8", newline="") as handle:
        if links:
            handle.write("\n".join(links) + "\n")

    return len(links)
