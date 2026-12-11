from __future__ import annotations

import csv
from pathlib import Path


_CONFIDENCE_RANK = {
    "high_confidence": 3,
    "medium_confidence": 2,
    "low_confidence": 1,
    "suspect_match": 0,
}

_COVERAGE_RANK = {
    "dense_coverage": 6,
    "moderate_coverage": 5,
    "fragmented_archive": 4,
    "split_chapter_coverage": 4,
    "partial_coverage": 3,
    "sparse_coverage": 2,
    "no_chapters": 1,
    "no_match": 0,
    "error": -1,
}

SUBSET_EXTRA_COLUMNS = ["selection_strategy", "selection_reason"]
FULL_COVERAGE_STATUSES = {"dense_coverage", "moderate_coverage"}


def _is_matched(row: dict[str, str]) -> bool:
    return bool((row.get("matched_title") or "").strip())


def _is_trusted(row: dict[str, str]) -> bool:
    return _is_matched(row) and (row.get("suspect_match", "").strip().lower() != "true")


def _confidence_value(row: dict[str, str]) -> tuple[int, float]:
    label = row.get("confidence_label", "")
    try:
        confidence = float(row.get("match_confidence", "") or 0.0)
    except ValueError:
        confidence = 0.0
    return (_CONFIDENCE_RANK.get(label, -1), confidence)


def _coverage_value(row: dict[str, str]) -> tuple[int, int]:
    try:
        chapter_count = int(float(row.get("chapter_count", "") or 0))
    except ValueError:
        chapter_count = 0
    coverage_rank = _COVERAGE_RANK.get(row.get("coverage_status", ""), -1)
    return (chapter_count, coverage_rank)


def _match_key(row: dict[str, str]) -> tuple[int, float, int, int]:
    confidence_rank, confidence = _confidence_value(row)
    chapter_count, coverage_rank = _coverage_value(row)
    return (confidence_rank, confidence, coverage_rank, chapter_count)


def _coverage_key(row: dict[str, str]) -> tuple[int, int, int, float]:
    chapter_count, coverage_rank = _coverage_value(row)
    confidence_rank, confidence = _confidence_value(row)
    return (chapter_count, coverage_rank, confidence_rank, confidence)


def _trusted_key(row: dict[str, str]) -> tuple[int, float, int, int]:
    confidence_rank, confidence = _confidence_value(row)
    chapter_count, coverage_rank = _coverage_value(row)
    return (confidence_rank, confidence, coverage_rank, chapter_count)


def choose_best_row(rows: list[dict[str, str]], strategy: str) -> tuple[dict[str, str], str]:
    matched_rows = [row for row in rows if _is_matched(row)]
    trusted_rows = [row for row in rows if _is_trusted(row)]

    if strategy == "match":
        if matched_rows:
            return max(matched_rows, key=_match_key), "match"
        return rows[0], "no_match_fallback"

    if strategy == "coverage":
        if trusted_rows:
            return max(trusted_rows, key=_coverage_key), "coverage"
        if matched_rows:
            return max(matched_rows, key=_coverage_key), "coverage_fallback_to_match"
        return rows[0], "no_match_fallback"

    if strategy == "trusted":
        if trusted_rows:
            return max(trusted_rows, key=_trusted_key), "trusted"
        if matched_rows:
            return max(matched_rows, key=_match_key), "trusted_fallback_to_match"
        return rows[0], "no_match_fallback"

    raise ValueError(f"unknown subset strategy: {strategy}")


def build_subset_rows(
    rows: list[dict[str, str]],
    strategy: str,
    *,
    keep_coverage_statuses: set[str] | None = None,
    require_trusted: bool = False,
) -> list[dict[str, str]]:
    grouped: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for row in rows:
        key = (
            row.get("input_title", ""),
            row.get("input_author", ""),
            row.get("input_artist", ""),
        )
        grouped.setdefault(key, []).append(row)

    selected_rows: list[dict[str, str]] = []
    for group_rows in grouped.values():
        selected, reason = choose_best_row(group_rows, strategy)
        copied = dict(selected)
        copied["selection_strategy"] = strategy
        copied["selection_reason"] = reason
        if require_trusted and not _is_trusted(copied):
            continue
        if keep_coverage_statuses and copied.get("coverage_status", "") not in keep_coverage_statuses:
            continue
        selected_rows.append(copied)
    return selected_rows


def write_subset_csv(
    input_path: str | Path,
    output_path: str | Path,
    strategy: str,
    *,
    keep_coverage_statuses: set[str] | None = None,
    require_trusted: bool = False,
) -> int:
    input_file = Path(input_path)
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with input_file.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        if reader.fieldnames is None:
            raise ValueError("input results CSV is missing a header row")
        header = list(reader.fieldnames)

    selected_rows = build_subset_rows(
        rows,
        strategy,
        keep_coverage_statuses=keep_coverage_statuses,
        require_trusted=require_trusted,
    )
    final_header = header + [column for column in SUBSET_EXTRA_COLUMNS if column not in header]

    with output_file.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=final_header)
        writer.writeheader()
        for row in selected_rows:
            writer.writerow({column: row.get(column, "") for column in final_header})

    return len(selected_rows)
