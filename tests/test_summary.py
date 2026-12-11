from __future__ import annotations

import unittest

from manga_finder.models import ChapterScanResult
from manga_finder.summary import annotate_group_summaries


class SummaryTests(unittest.TestCase):
    def test_group_summary_annotations_choose_distinct_best_rows(self) -> None:
        results = [
            ChapterScanResult(
                input_title="Example",
                input_author="",
                input_artist="",
                site="SiteA",
                matched_title="Example",
                match_confidence=99.0,
                confidence_label="high_confidence",
                coverage_status="no_chapters",
            ),
            ChapterScanResult(
                input_title="Example",
                input_author="",
                input_artist="",
                site="SiteB",
                matched_title="Example",
                match_confidence=82.0,
                confidence_label="medium_confidence",
                coverage_status="dense_coverage",
                chapter_numbers=list(range(1, 201)),
            ),
            ChapterScanResult(
                input_title="Example",
                input_author="",
                input_artist="",
                site="SiteC",
                matched_title="Example Alt",
                match_confidence=91.0,
                confidence_label="high_confidence",
                coverage_status="moderate_coverage",
                chapter_numbers=list(range(1, 121)),
            ),
            ChapterScanResult(
                input_title="Example",
                input_author="",
                input_artist="",
                site="SiteD",
                matched_title="",
                confidence_label="suspect_match",
                coverage_status="no_match",
                suspect_match=True,
            ),
        ]

        annotate_group_summaries(results)

        for result in results:
            self.assertEqual(result.best_match_site, "SiteA")
            self.assertEqual(result.best_match_title, "Example")
            self.assertEqual(result.best_match_confidence, 99.0)
            self.assertEqual(result.best_coverage_site, "SiteB")
            self.assertEqual(result.best_coverage_title, "Example")
            self.assertEqual(result.best_coverage_chapter_count, 200)
            self.assertEqual(result.best_coverage_status, "dense_coverage")
            self.assertEqual(result.best_trusted_site, "SiteA")
            self.assertEqual(result.best_trusted_title, "Example")
            self.assertEqual(result.best_trusted_confidence, 99.0)
            self.assertEqual(result.best_trusted_coverage_status, "no_chapters")
            self.assertEqual(result.best_trusted_chapter_count, 0)
