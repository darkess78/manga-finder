from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ChapterCoverageAnalysis:
    total_numeric_count: int
    integer_count: int
    decimal_count: int
    implied_integer_count: int
    min_chapter: int
    max_chapter: int
    span: int
    coverage_ratio: float
    starts_late: bool
    split_chapter_heavy: bool
    decimal_heavy: bool
    contiguous_prefix_count: int
    largest_gap: int
    fragmented_archive: bool


def normalize_chapter_number(value: float) -> float | int:
    if float(value).is_integer():
        return int(value)
    return value


def clean_chapter_numbers(chapters: list[float]) -> list[float]:
    cleaned = sorted({float(c) for c in chapters if c is not None and float(c) > 0})
    return cleaned


def _missing_gap_lengths(values: list[int]) -> list[int]:
    lengths: list[int] = []
    for current, nxt in zip(values, values[1:]):
        gap = nxt - current - 1
        if gap > 0:
            lengths.append(gap)
    return lengths


def _contiguous_prefix_count(values: list[int]) -> int:
    if not values:
        return 0

    count = 1
    previous = values[0]
    for value in values[1:]:
        if value != previous + 1:
            break
        count += 1
        previous = value
    return count


def analyze_chapter_coverage(chapters: list[float]) -> ChapterCoverageAnalysis:
    cleaned = clean_chapter_numbers(chapters)
    integer_chapters = sorted({int(c) for c in cleaned if float(c).is_integer() and float(c) > 0})
    implied_integer_chapters = sorted({int(c) for c in cleaned if float(c) >= 1})
    decimal_count = max(len(cleaned) - len(integer_chapters), 0)

    if not implied_integer_chapters:
        return ChapterCoverageAnalysis(
            total_numeric_count=len(cleaned),
            integer_count=0,
            decimal_count=decimal_count,
            implied_integer_count=0,
            min_chapter=0,
            max_chapter=0,
            span=0,
            coverage_ratio=0.0,
            starts_late=False,
            split_chapter_heavy=False,
            decimal_heavy=False,
            contiguous_prefix_count=0,
            largest_gap=0,
            fragmented_archive=False,
        )

    min_chapter = implied_integer_chapters[0]
    max_chapter = implied_integer_chapters[-1]
    span = max_chapter - min_chapter + 1
    coverage_ratio = len(integer_chapters) / span if span > 0 else 0.0
    starts_late = min_chapter > 3 and max_chapter >= 20 and (min_chapter / max(max_chapter, 1)) >= 0.15
    split_chapter_heavy = (
        decimal_count >= 3
        and len(implied_integer_chapters) >= 5
        and len(integer_chapters) <= max(2, len(implied_integer_chapters) // 4)
    )
    decimal_heavy = (
        decimal_count >= 10
        and len(cleaned) >= 25
        and (decimal_count / max(len(cleaned), 1)) >= 0.15
    )
    contiguous_prefix_count = _contiguous_prefix_count(implied_integer_chapters)
    largest_gap = max(_missing_gap_lengths(implied_integer_chapters), default=0)
    tail_count = len(implied_integer_chapters) - contiguous_prefix_count
    fragmented_archive = (
        min_chapter == 1
        and contiguous_prefix_count >= max(20, len(implied_integer_chapters) // 3)
        and largest_gap >= max(12, span // 8)
        and tail_count > 0
        and tail_count <= max(25, contiguous_prefix_count // 4)
    )

    return ChapterCoverageAnalysis(
        total_numeric_count=len(cleaned),
        integer_count=len(integer_chapters),
        decimal_count=decimal_count,
        implied_integer_count=len(implied_integer_chapters),
        min_chapter=min_chapter,
        max_chapter=max_chapter,
        span=span,
        coverage_ratio=coverage_ratio,
        starts_late=starts_late,
        split_chapter_heavy=split_chapter_heavy,
        decimal_heavy=decimal_heavy,
        contiguous_prefix_count=contiguous_prefix_count,
        largest_gap=largest_gap,
        fragmented_archive=fragmented_archive,
    )


def chapter_coverage_stats(chapters: list[float]) -> tuple[int, int, int, float]:
    analysis = analyze_chapter_coverage(chapters)
    return analysis.min_chapter, analysis.max_chapter, analysis.span, analysis.coverage_ratio


def find_missing_integer_chapters(chapters: list[float]) -> list[float]:
    analysis = analyze_chapter_coverage(chapters)
    if analysis.implied_integer_count < 2:
        return []

    if analysis.split_chapter_heavy or analysis.fragmented_archive:
        return []

    if analysis.span >= 25 and analysis.coverage_ratio < 0.6:
        return []

    if analysis.decimal_heavy and analysis.largest_gap >= 3:
        return []

    implied_present = sorted({int(c) for c in chapters if float(c) >= 1})
    missing: list[float] = []
    for current, nxt in zip(implied_present, implied_present[1:]):
        if nxt - current > 1:
            missing.extend(range(current + 1, nxt))
    return [float(x) for x in missing]
