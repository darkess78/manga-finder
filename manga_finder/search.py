from __future__ import annotations

from collections.abc import Iterator

from .models import ChapterScanResult, MangaInput
from .sites import get_site_adapters


def scan_titles_iter(
    entries: list[MangaInput],
    site_names: list[str] | None = None,
    delay_seconds: float = 0.5,
) -> Iterator[tuple[int, MangaInput, list[ChapterScanResult]]]:
    adapters = get_site_adapters(site_names, delay_seconds=delay_seconds)

    for index, entry in enumerate(entries, start=1):
        print(f"[{index}/{len(entries)}] {entry.title}")
        entry_results: list[ChapterScanResult] = []
        for adapter in adapters:
            print(f"  - {adapter.name}")
            result = adapter.scan(entry)
            entry_results.append(result)
        yield index, entry, entry_results


def scan_titles(
    entries: list[MangaInput],
    site_names: list[str] | None = None,
    delay_seconds: float = 0.5,
) -> list[ChapterScanResult]:
    results: list[ChapterScanResult] = []
    for _, _, entry_results in scan_titles_iter(entries, site_names=site_names, delay_seconds=delay_seconds):
        results.extend(entry_results)
    return results
