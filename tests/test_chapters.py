from __future__ import annotations

import unittest

from manga_finder.chapters import analyze_chapter_coverage, find_missing_integer_chapters


class ChapterTests(unittest.TestCase):
    def test_missing_integer_chapters_detects_simple_gap(self) -> None:
        missing = find_missing_integer_chapters([1, 2, 4, 5])
        self.assertEqual(missing, [3.0])

    def test_split_heavy_coverage_is_detected(self) -> None:
        analysis = analyze_chapter_coverage([1.0, 2.1, 2.2, 3.1, 3.2, 4.1, 4.2, 5.1])
        self.assertTrue(analysis.split_chapter_heavy)

    def test_split_heavy_sequences_do_not_infer_missing_whole_numbers(self) -> None:
        missing = find_missing_integer_chapters([1.0, 2.1, 2.2, 3.1, 3.2, 4.1, 4.2, 5.1])
        self.assertEqual(missing, [])

    def test_fragmented_archive_is_detected(self) -> None:
        analysis = analyze_chapter_coverage([*range(1, 62), 182, 187])
        self.assertTrue(analysis.fragmented_archive)
        self.assertEqual(analysis.contiguous_prefix_count, 61)
        self.assertEqual(analysis.largest_gap, 120)

    def test_fragmented_archive_does_not_infer_missing_whole_numbers(self) -> None:
        missing = find_missing_integer_chapters([*range(1, 62), 182, 187])
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
