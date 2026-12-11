from __future__ import annotations

import csv
from pathlib import Path
from typing import TextIO

from .models import ChapterScanResult, chapter_list_display


CSV_HEADER = [
    "input_title",
    "input_author",
    "input_artist",
    "site",
    "match_confidence",
    "confidence_label",
    "coverage_status",
    "suspect_match",
    "matched_title",
    "matched_url",
    "chapter_count",
    "min_chapter",
    "max_chapter",
    "missing_chapters",
    "best_match_site",
    "best_match_title",
    "best_match_confidence",
    "best_coverage_site",
    "best_coverage_title",
    "best_coverage_chapter_count",
    "best_coverage_status",
    "best_trusted_site",
    "best_trusted_title",
    "best_trusted_confidence",
    "best_trusted_coverage_status",
    "best_trusted_chapter_count",
    "notes",
]


def result_to_row(result: ChapterScanResult) -> list[str | float | int]:
    return [
        result.input_title,
        result.input_author,
        result.input_artist,
        result.site,
        result.match_confidence,
        result.confidence_label,
        result.coverage_status,
        str(result.suspect_match).lower(),
        result.matched_title,
        result.matched_url,
        result.chapter_count,
        result.min_chapter if result.min_chapter is not None else "",
        result.max_chapter if result.max_chapter is not None else "",
        chapter_list_display(result.missing_chapters),
        result.best_match_site,
        result.best_match_title,
        result.best_match_confidence,
        result.best_coverage_site,
        result.best_coverage_title,
        result.best_coverage_chapter_count,
        result.best_coverage_status,
        result.best_trusted_site,
        result.best_trusted_title,
        result.best_trusted_confidence,
        result.best_trusted_coverage_status,
        result.best_trusted_chapter_count,
        result.notes,
    ]


class ResultCsvWriter:
    def __init__(self, path: str | Path, append: bool = False) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.append = append
        mode = "a" if append else "w"
        self._file: TextIO = self.path.open(mode, encoding="utf-8", newline="")
        self._writer = csv.writer(self._file)
        if not append or self.path.stat().st_size == 0:
            self._writer.writerow(CSV_HEADER)
            self._file.flush()

    def write_result(self, result: ChapterScanResult, flush: bool = False) -> None:
        self._writer.writerow(result_to_row(result))
        if flush:
            self.flush()

    def flush(self) -> None:
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> ResultCsvWriter:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def write_results_csv(path: str | Path, results: list[ChapterScanResult]) -> None:
    with ResultCsvWriter(path, append=False) as writer:
        for result in results:
            writer.write_result(result)
