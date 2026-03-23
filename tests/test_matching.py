from __future__ import annotations

import unittest

from manga_finder.matching import score_title_match, title_search_variants
from manga_finder.models import MangaInput


class MatchingTests(unittest.TestCase):
    def test_alias_title_scores_high(self) -> None:
        score = score_title_match(MangaInput("Shingeki no Kyojin"), "Attack on Titan")
        self.assertGreaterEqual(score, 95.0)

    def test_false_positive_is_penalized(self) -> None:
        score = score_title_match(MangaInput("One Punch Man"), "One Punch-Man - One-Hurricane (Doujinshi)")
        self.assertLess(score, 50.0)

    def test_search_variants_include_head_segment(self) -> None:
        variants = title_search_variants("Komi-san wa, Comyushou desu.: Extra")
        self.assertIn("Komi-san wa, Comyushou desu.: Extra", variants)
        self.assertIn("Komi-san wa", variants)


if __name__ == "__main__":
    unittest.main()
