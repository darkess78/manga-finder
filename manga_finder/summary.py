from __future__ import annotations

from .models import ChapterScanResult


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


def _is_matched(result: ChapterScanResult) -> bool:
    return bool(result.matched_title.strip())


def _is_trusted(result: ChapterScanResult) -> bool:
    return _is_matched(result) and not result.suspect_match


def _confidence_value(result: ChapterScanResult) -> tuple[int, float]:
    return (_CONFIDENCE_RANK.get(result.confidence_label, -1), result.match_confidence)


def _coverage_value(result: ChapterScanResult) -> tuple[int, int]:
    return (result.chapter_count, _COVERAGE_RANK.get(result.coverage_status, -1))


def _best_match_key(result: ChapterScanResult) -> tuple[int, int, float, int, int]:
    confidence_rank, confidence = _confidence_value(result)
    chapter_count, coverage_rank = _coverage_value(result)
    return (confidence_rank, int(not result.suspect_match), confidence, coverage_rank, chapter_count)


def _best_coverage_key(result: ChapterScanResult) -> tuple[int, int, int, float]:
    chapter_count, coverage_rank = _coverage_value(result)
    confidence_rank, confidence = _confidence_value(result)
    return (chapter_count, coverage_rank, confidence_rank, confidence)


def _best_trusted_key(result: ChapterScanResult) -> tuple[int, float, int, int]:
    confidence_rank, confidence = _confidence_value(result)
    chapter_count, coverage_rank = _coverage_value(result)
    return (confidence_rank, confidence, coverage_rank, chapter_count)


def annotate_group_summaries(results: list[ChapterScanResult]) -> list[ChapterScanResult]:
    matched_results = [result for result in results if _is_matched(result)]
    trusted_results = [result for result in results if _is_trusted(result)]

    best_match = max(matched_results, key=_best_match_key, default=None)
    best_coverage = max(trusted_results or matched_results, key=_best_coverage_key, default=None)
    best_trusted = max(trusted_results, key=_best_trusted_key, default=None)

    for result in results:
        if best_match is not None:
            result.best_match_site = best_match.site
            result.best_match_title = best_match.matched_title
            result.best_match_confidence = best_match.match_confidence

        if best_coverage is not None:
            result.best_coverage_site = best_coverage.site
            result.best_coverage_title = best_coverage.matched_title
            result.best_coverage_chapter_count = best_coverage.chapter_count
            result.best_coverage_status = best_coverage.coverage_status

        if best_trusted is not None:
            result.best_trusted_site = best_trusted.site
            result.best_trusted_title = best_trusted.matched_title
            result.best_trusted_confidence = best_trusted.match_confidence
            result.best_trusted_coverage_status = best_trusted.coverage_status
            result.best_trusted_chapter_count = best_trusted.chapter_count

    return results
