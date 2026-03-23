from __future__ import annotations

import unittest

from manga_finder.models import MangaInput, SeriesMatch
from manga_finder.sites import get_site_adapters
from manga_finder.sites.base import SiteAdapter


class FakeAdapter(SiteAdapter):
    name = "Fake"
    base_url = "https://example.invalid"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        return [
            SeriesMatch(site=self.name, matched_title="Completely Wrong Series", url="https://example.invalid/wrong"),
            SeriesMatch(site=self.name, matched_title="Attack on Titan", url="https://example.invalid/right"),
        ]

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        if match.matched_title == "Attack on Titan":
            return [1, 2, 3, 5, 6, 7.1, 7.2]
        return []


class EmptyAdapter(SiteAdapter):
    name = "Empty"
    base_url = "https://example.invalid"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        return []


class SiteAdapterTests(unittest.TestCase):
    def test_scan_picks_best_title_match_and_builds_coverage(self) -> None:
        result = FakeAdapter(delay_seconds=0).scan(MangaInput("Shingeki no Kyojin"))
        self.assertEqual(result.matched_title, "Attack on Titan")
        self.assertEqual(result.confidence_label, "high_confidence")
        self.assertEqual(result.coverage_status, "moderate_coverage")
        self.assertEqual(result.missing_chapters, [4.0])

    def test_scan_without_match_returns_no_match_status(self) -> None:
        result = EmptyAdapter(delay_seconds=0).scan(MangaInput("Unknown Title"))
        self.assertEqual(result.coverage_status, "no_match")
        self.assertTrue(result.suspect_match)

    def test_get_site_adapters_keeps_requested_order(self) -> None:
        adapters = get_site_adapters(["MangaBuddy", "MangaDex"], delay_seconds=0)
        self.assertEqual([adapter.name for adapter in adapters], ["MangaBuddy", "MangaDex"])

    def test_get_site_adapters_rejects_unknown_names(self) -> None:
        with self.assertRaises(ValueError):
            get_site_adapters(["DoesNotExist"], delay_seconds=0)


if __name__ == "__main__":
    unittest.main()
