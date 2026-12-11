from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor, as_completed

from .models import ChapterScanResult, MangaInput
from .sites import get_site_adapters
from .summary import annotate_group_summaries


def scan_titles_iter(
    entries: list[MangaInput],
    site_names: list[str] | None = None,
    delay_seconds: float = 0.5,
    site_workers: int = 1,
) -> Iterator[tuple[int, MangaInput, list[ChapterScanResult]]]:
    adapters = get_site_adapters(site_names, delay_seconds=delay_seconds)
    worker_count = max(1, min(int(site_workers), len(adapters)))
    executor: ThreadPoolExecutor | None = None

    if worker_count > 1:
        executor = ThreadPoolExecutor(max_workers=worker_count)

    try:
        for index, entry in enumerate(entries, start=1):
            print(f"[{index}/{len(entries)}] {entry.title}")
            if executor is None:
                entry_results: list[ChapterScanResult] = []
                for adapter in adapters:
                    print(f"  - {adapter.name}")
                    result = adapter.scan(entry)
                    entry_results.append(result)
                annotate_group_summaries(entry_results)
                yield index, entry, entry_results
                continue

            entry_results = [ChapterScanResult(entry.title, entry.author, entry.artist, adapter.name) for adapter in adapters]
            future_map: dict[Future[ChapterScanResult], int] = {}

            for adapter_index, adapter in enumerate(adapters):
                print(f"  - {adapter.name}")
                future_map[executor.submit(adapter.scan, entry)] = adapter_index

            for future in as_completed(future_map):
                adapter_index = future_map[future]
                entry_results[adapter_index] = future.result()

            annotate_group_summaries(entry_results)
            yield index, entry, entry_results
    finally:
        if executor is not None:
            executor.shutdown(wait=True)


def scan_titles(
    entries: list[MangaInput],
    site_names: list[str] | None = None,
    delay_seconds: float = 0.5,
    site_workers: int = 1,
) -> list[ChapterScanResult]:
    results: list[ChapterScanResult] = []
    for _, _, entry_results in scan_titles_iter(
        entries,
        site_names=site_names,
        delay_seconds=delay_seconds,
        site_workers=site_workers,
    ):
        results.extend(entry_results)
    return results
