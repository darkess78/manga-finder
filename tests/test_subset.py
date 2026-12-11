from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from manga_finder.subset import FULL_COVERAGE_STATUSES, build_subset_rows, write_subset_csv


class SubsetTests(unittest.TestCase):
    def test_trusted_strategy_prefers_highest_confidence_non_suspect_row(self) -> None:
        rows = [
            {
                "input_title": "Example",
                "input_author": "",
                "input_artist": "",
                "site": "SiteA",
                "matched_title": "Example",
                "match_confidence": "92.0",
                "confidence_label": "high_confidence",
                "coverage_status": "no_chapters",
                "suspect_match": "false",
                "chapter_count": "0",
            },
            {
                "input_title": "Example",
                "input_author": "",
                "input_artist": "",
                "site": "SiteB",
                "matched_title": "Example",
                "match_confidence": "81.0",
                "confidence_label": "medium_confidence",
                "coverage_status": "dense_coverage",
                "suspect_match": "false",
                "chapter_count": "200",
            },
        ]

        selected = build_subset_rows(rows, "trusted")
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["site"], "SiteA")
        self.assertEqual(selected[0]["selection_reason"], "trusted")

    def test_coverage_strategy_prefers_highest_chapter_count(self) -> None:
        rows = [
            {
                "input_title": "Example",
                "input_author": "",
                "input_artist": "",
                "site": "SiteA",
                "matched_title": "Example",
                "match_confidence": "99.0",
                "confidence_label": "high_confidence",
                "coverage_status": "no_chapters",
                "suspect_match": "false",
                "chapter_count": "0",
            },
            {
                "input_title": "Example",
                "input_author": "",
                "input_artist": "",
                "site": "SiteB",
                "matched_title": "Example",
                "match_confidence": "80.0",
                "confidence_label": "medium_confidence",
                "coverage_status": "dense_coverage",
                "suspect_match": "false",
                "chapter_count": "250",
            },
        ]

        selected = build_subset_rows(rows, "coverage")
        self.assertEqual(selected[0]["site"], "SiteB")
        self.assertEqual(selected[0]["selection_reason"], "coverage")

    def test_trusted_strategy_falls_back_to_match_when_only_suspect_rows_exist(self) -> None:
        rows = [
            {
                "input_title": "Example",
                "input_author": "",
                "input_artist": "",
                "site": "SiteA",
                "matched_title": "Wrong Maybe",
                "match_confidence": "40.0",
                "confidence_label": "suspect_match",
                "coverage_status": "dense_coverage",
                "suspect_match": "true",
                "chapter_count": "100",
            },
            {
                "input_title": "Example",
                "input_author": "",
                "input_artist": "",
                "site": "SiteB",
                "matched_title": "",
                "match_confidence": "0.0",
                "confidence_label": "suspect_match",
                "coverage_status": "no_match",
                "suspect_match": "true",
                "chapter_count": "0",
            },
        ]

        selected = build_subset_rows(rows, "trusted")
        self.assertEqual(selected[0]["site"], "SiteA")
        self.assertEqual(selected[0]["selection_reason"], "trusted_fallback_to_match")

    def test_build_subset_rows_can_keep_only_full_coverage(self) -> None:
        rows = [
            {
                "input_title": "Example A",
                "input_author": "",
                "input_artist": "",
                "site": "SiteA",
                "matched_title": "Example A",
                "match_confidence": "95.0",
                "confidence_label": "high_confidence",
                "coverage_status": "dense_coverage",
                "suspect_match": "false",
                "chapter_count": "100",
            },
            {
                "input_title": "Example B",
                "input_author": "",
                "input_artist": "",
                "site": "SiteB",
                "matched_title": "Example B",
                "match_confidence": "95.0",
                "confidence_label": "high_confidence",
                "coverage_status": "partial_coverage",
                "suspect_match": "false",
                "chapter_count": "10",
            },
        ]

        selected = build_subset_rows(rows, "trusted", keep_coverage_statuses=FULL_COVERAGE_STATUSES)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["input_title"], "Example A")

    def test_build_subset_rows_can_require_trusted(self) -> None:
        rows = [
            {
                "input_title": "Example A",
                "input_author": "",
                "input_artist": "",
                "site": "SiteA",
                "matched_title": "Wrong Maybe",
                "match_confidence": "40.0",
                "confidence_label": "suspect_match",
                "coverage_status": "dense_coverage",
                "suspect_match": "true",
                "chapter_count": "100",
            },
            {
                "input_title": "Example B",
                "input_author": "",
                "input_artist": "",
                "site": "SiteB",
                "matched_title": "Example B",
                "match_confidence": "95.0",
                "confidence_label": "high_confidence",
                "coverage_status": "dense_coverage",
                "suspect_match": "false",
                "chapter_count": "100",
            },
        ]

        selected = build_subset_rows(rows, "trusted", require_trusted=True)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["input_title"], "Example B")

    def test_write_subset_csv_reduces_to_one_row_per_title(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            input_path = Path(tmpdir) / "input.csv"
            output_path = Path(tmpdir) / "output.csv"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=[
                        "input_title",
                        "input_author",
                        "input_artist",
                        "site",
                        "matched_title",
                        "match_confidence",
                        "confidence_label",
                        "coverage_status",
                        "suspect_match",
                        "chapter_count",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "input_title": "Example A",
                        "input_author": "",
                        "input_artist": "",
                        "site": "SiteA",
                        "matched_title": "Example A",
                        "match_confidence": "95.0",
                        "confidence_label": "high_confidence",
                        "coverage_status": "dense_coverage",
                        "suspect_match": "false",
                        "chapter_count": "100",
                    }
                )
                writer.writerow(
                    {
                        "input_title": "Example B",
                        "input_author": "",
                        "input_artist": "",
                        "site": "SiteB",
                        "matched_title": "Example B",
                        "match_confidence": "90.0",
                        "confidence_label": "high_confidence",
                        "coverage_status": "moderate_coverage",
                        "suspect_match": "false",
                        "chapter_count": "50",
                    }
                )

            written = write_subset_csv(input_path, output_path, "trusted")
            self.assertEqual(written, 2)

            with output_path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))

            self.assertEqual(len(rows), 2)
            self.assertIn("selection_strategy", rows[0])
            self.assertIn("selection_reason", rows[0])
