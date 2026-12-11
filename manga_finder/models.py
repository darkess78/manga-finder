from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable


@dataclass(slots=True)
class MangaInput:
    title: str
    author: str = ""
    artist: str = ""


@dataclass(slots=True)
class SeriesMatch:
    site: str
    matched_title: str
    url: str
    confidence: float = 0.0
    notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ChapterScanResult:
    input_title: str
    input_author: str
    input_artist: str
    site: str
    matched_title: str = ""
    matched_url: str = ""
    match_confidence: float = 0.0
    confidence_label: str = "unknown"
    coverage_status: str = "unknown"
    suspect_match: bool = False
    chapter_numbers: list[float] = field(default_factory=list)
    missing_chapters: list[float] = field(default_factory=list)
    notes: str = ""
    best_match_site: str = ""
    best_match_title: str = ""
    best_match_confidence: float = 0.0
    best_coverage_site: str = ""
    best_coverage_title: str = ""
    best_coverage_chapter_count: int = 0
    best_coverage_status: str = ""
    best_trusted_site: str = ""
    best_trusted_title: str = ""
    best_trusted_confidence: float = 0.0
    best_trusted_coverage_status: str = ""
    best_trusted_chapter_count: int = 0

    @property
    def chapter_count(self) -> int:
        return len(self.chapter_numbers)

    @property
    def min_chapter(self) -> float | None:
        return min(self.chapter_numbers) if self.chapter_numbers else None

    @property
    def max_chapter(self) -> float | None:
        return max(self.chapter_numbers) if self.chapter_numbers else None


def chapter_list_display(values: Iterable[float]) -> str:
    cleaned: list[str] = []
    for value in values:
        if float(value).is_integer():
            cleaned.append(str(int(value)))
        else:
            cleaned.append(str(value))
    return "[" + ", ".join(cleaned) + "]"
