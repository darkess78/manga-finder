from __future__ import annotations

import threading
import time
import unittest
from unittest.mock import patch

from manga_finder.models import ChapterScanResult, MangaInput
from manga_finder.search import scan_titles_iter


class _OverlapTracker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.active = 0
        self.saw_overlap = False

    def enter(self) -> None:
        with self._lock:
            self.active += 1
            if self.active > 1:
                self.saw_overlap = True

    def exit(self) -> None:
        with self._lock:
            self.active -= 1


class _SlowAdapter:
    def __init__(self, name: str, tracker: _OverlapTracker, delay: float = 0.05) -> None:
        self.name = name
        self._tracker = tracker
        self._delay = delay

    def scan(self, entry: MangaInput) -> ChapterScanResult:
        self._tracker.enter()
        try:
            time.sleep(self._delay)
            return ChapterScanResult(
                input_title=entry.title,
                input_author=entry.author,
                input_artist=entry.artist,
                site=self.name,
                matched_title=entry.title,
                match_confidence=100.0,
                confidence_label="high_confidence",
                coverage_status="no_chapters",
            )
        finally:
            self._tracker.exit()


class SearchTests(unittest.TestCase):
    def test_scan_titles_iter_runs_sites_in_parallel_when_workers_gt_one(self) -> None:
        tracker = _OverlapTracker()
        adapters = [_SlowAdapter("SiteA", tracker), _SlowAdapter("SiteB", tracker)]

        with patch("manga_finder.search.get_site_adapters", return_value=adapters):
            batches = list(scan_titles_iter([MangaInput("Attack on Titan")], delay_seconds=0, site_workers=2))

        self.assertEqual(len(batches), 1)
        _, _, results = batches[0]
        self.assertEqual([result.site for result in results], ["SiteA", "SiteB"])
        self.assertTrue(tracker.saw_overlap)
