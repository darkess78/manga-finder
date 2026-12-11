from __future__ import annotations

import unittest

from manga_finder.models import MangaInput, SeriesMatch
from manga_finder.sites import get_site_adapters
from manga_finder.sites.asurascans import AsuraScansAdapter
from manga_finder.sites.base import SiteAdapter
from manga_finder.sites.flamecomics import FlameComicsAdapter
from manga_finder.sites.gdscans import GDScansAdapter
from manga_finder.sites.weebdex import WeebDexAdapter
from manga_finder.sites.webtoons import WebtoonsAdapter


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


class WrongOnlyAdapter(SiteAdapter):
    name = "WrongOnly"
    base_url = "https://example.invalid"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        return [SeriesMatch(site=self.name, matched_title="Completely Different Series", url="https://example.invalid/wrong")]


class TinyEarlySampleAdapter(SiteAdapter):
    name = "TinyEarly"
    base_url = "https://example.invalid"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        return [SeriesMatch(site=self.name, matched_title="Demon Slayer: Kimetsu no Yaiba", url="https://example.invalid/title")]

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        return [1, 2, 3]


class FragmentedArchiveAdapter(SiteAdapter):
    name = "Fragmented"
    base_url = "https://example.invalid"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        return [SeriesMatch(site=self.name, matched_title="Demon Slayer: Kimetsu no Yaiba", url="https://example.invalid/title")]

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        return [*range(1, 62), 182, 187]


class FallbackVariantAdapter(SiteAdapter):
    name = "FallbackVariant"
    base_url = "https://example.invalid"

    def __init__(self, delay_seconds: float = 0.5) -> None:
        super().__init__(delay_seconds=delay_seconds)
        self.queries: list[str] = []

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        self.queries.append(query)
        if query == "Kimetsu no Yaiba":
            return [SeriesMatch(site=self.name, matched_title="Demon Slayer: Kimetsu no Yaiba", url="https://example.invalid/title")]
        return []

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        return []


class RawHitStopsFallbackAdapter(SiteAdapter):
    name = "RawHitStopsFallback"
    base_url = "https://example.invalid"

    def __init__(self, delay_seconds: float = 0.5) -> None:
        super().__init__(delay_seconds=delay_seconds)
        self.queries: list[str] = []

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        self.queries.append(query)
        if query == entry.title:
            return [SeriesMatch(site=self.name, matched_title=entry.title, url="https://example.invalid/exact")]
        return []

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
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

    def test_implausible_top_candidate_is_treated_as_no_match(self) -> None:
        result = WrongOnlyAdapter(delay_seconds=0).scan(MangaInput("Unknown Title"))
        self.assertEqual(result.coverage_status, "no_match")
        self.assertEqual(result.matched_title, "")
        self.assertIn("below confidence floor", result.notes)

    def test_tiny_early_sample_is_not_labeled_dense(self) -> None:
        result = TinyEarlySampleAdapter(delay_seconds=0).scan(MangaInput("Kimetsu no Yaiba"))
        self.assertEqual(result.coverage_status, "partial_coverage")
        self.assertIn("very small early chapter sample", result.notes)

    def test_fragmented_archive_status_and_gap_suppression(self) -> None:
        result = FragmentedArchiveAdapter(delay_seconds=0).scan(MangaInput("Kimetsu no Yaiba"))
        self.assertEqual(result.coverage_status, "fragmented_archive")
        self.assertEqual(result.missing_chapters, [])
        self.assertIn("discontinuous archive", result.notes)
        self.assertIn("fragmented archive", result.notes)

    def test_search_falls_back_to_title_parts_after_empty_raw_results(self) -> None:
        adapter = FallbackVariantAdapter(delay_seconds=0)
        result = adapter.scan(MangaInput("Demon Slayer: Kimetsu no Yaiba"))
        self.assertEqual(result.matched_title, "Demon Slayer: Kimetsu no Yaiba")
        self.assertEqual(adapter.queries[0], "Demon Slayer: Kimetsu no Yaiba")
        self.assertIn("Kimetsu no Yaiba", adapter.queries)

    def test_raw_hits_do_not_broaden_search_queries(self) -> None:
        adapter = RawHitStopsFallbackAdapter(delay_seconds=0)
        result = adapter.scan(MangaInput("Attack on Titan"))
        self.assertEqual(result.matched_title, "Attack on Titan")
        self.assertEqual(adapter.queries, ["Attack on Titan"])

    def test_chapter_text_extractor_handles_mangahere_style_links(self) -> None:
        adapter = TinyEarlySampleAdapter(delay_seconds=0)
        numbers = adapter._extract_chapter_numbers_from_text(
            "Ch.206 /manga/kimetsu_no_yaiba/c206/1.html Ch.205.6 /manga/kimetsu_no_yaiba/c205.6/1.html"
        )
        self.assertCountEqual(numbers, [205.6, 206.0])

    def test_get_site_adapters_keeps_requested_order(self) -> None:
        adapters = get_site_adapters(["MangaBuddy", "MangaDex"], delay_seconds=0)
        self.assertEqual([adapter.name for adapter in adapters], ["MangaBuddy", "MangaDex"])

    def test_get_site_adapters_rejects_unknown_names(self) -> None:
        with self.assertRaises(ValueError):
            get_site_adapters(["DoesNotExist"], delay_seconds=0)

    def test_get_site_adapters_accepts_space_separated_site_name(self) -> None:
        adapters = get_site_adapters(["Asura Scans"], delay_seconds=0)
        self.assertEqual([adapter.name for adapter in adapters], ["AsuraScans"])

    def test_get_site_adapters_accepts_other_spaced_names(self) -> None:
        adapters = get_site_adapters(["GD Scans", "Flame Comics"], delay_seconds=0)
        self.assertEqual([adapter.name for adapter in adapters], ["GDScans", "FlameComics"])

    def test_asurascans_match_parser_uses_public_url_and_alt_titles(self) -> None:
        adapter = AsuraScansAdapter(delay_seconds=0)
        matches = adapter._matches_from_search_payload(
            {
                "data": [
                    {
                        "title": "Nano Machine",
                        "slug": "nano-machine",
                        "public_url": "/comics/nano-machine-f6174291",
                        "alt_titles": ["Nano Mashin", "ナノ魔神"],
                    }
                ]
            }
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].matched_title, "Nano Machine")
        self.assertEqual(matches[0].url, "https://asurascans.com/comics/nano-machine-f6174291")
        self.assertEqual(matches[0].metadata["alt_titles"], ["Nano Mashin", "ナノ魔神"])

    def test_asurascans_match_parser_handles_null_data_payload(self) -> None:
        adapter = AsuraScansAdapter(delay_seconds=0)
        self.assertEqual(adapter._matches_from_search_payload({"data": None}), [])

    def test_asurascans_chapter_parser_filters_to_current_series(self) -> None:
        adapter = AsuraScansAdapter(delay_seconds=0)
        numbers = adapter._chapter_numbers_from_series_html(
            """
            <a href="/comics/nano-machine-f6174291/chapter/1">Chapter 1</a>
            <a href="/comics/nano-machine-f6174291/chapter/205.5">Chapter 205.5</a>
            <a href="/comics/other-series/chapter/99">Chapter 99</a>
            """,
            "https://asurascans.com/comics/nano-machine-f6174291",
        )
        self.assertEqual(numbers, [1.0, 205.5])

    def test_flamecomics_json_ld_chapter_parser_reads_positions(self) -> None:
        adapter = FlameComicsAdapter(delay_seconds=0)
        numbers = adapter._chapter_numbers_from_json_ld(
            """
            <script type="application/ld+json">
            {
              "@type": "CreativeWorkSeries",
              "hasPart": [
                {"position": "3.00"},
                {"position": "2.50"},
                {"position": "1.00"}
              ]
            }
            </script>
            """
        )
        self.assertEqual(numbers, [1.0, 2.5, 3.0])

    def test_flamecomics_page_data_parser_reads_series_chapters(self) -> None:
        adapter = FlameComicsAdapter(delay_seconds=0)
        numbers = adapter._chapter_numbers_from_page_data(
            """
            <script>
            {"props":{"pageProps":{"series":{"chapters":[
              {"series_id":1,"chapter":"205.50","token":"abc"},
              {"series_id":1,"chapter":"205.00","token":"def"},
              {"series_id":2,"chapter":"999.00","token":"zzz"}
            ]}}}}
            </script>
            """,
            "https://flamecomics.xyz/series/1",
        )
        self.assertEqual(numbers, [205.0, 205.5])

    def test_webtoons_episode_parser_reads_data_episode_numbers(self) -> None:
        adapter = WebtoonsAdapter(delay_seconds=0)
        numbers = adapter._episode_numbers_from_html(
            """
            <ul id="_listUl">
              <li data-episode-no="298"><a href="/viewer?title_no=1&episode_no=298">Episode 297</a></li>
              <li data-episode-no="297"><a href="/viewer?title_no=1&episode_no=297">Episode 296</a></li>
            </ul>
            """
        )
        self.assertEqual(numbers, [297.0, 298.0])

    def test_webtoons_pagination_helpers_detect_visible_pages_and_next_group(self) -> None:
        adapter = WebtoonsAdapter(delay_seconds=0)
        html = """
        <div class="paginate">
          <strong>1</strong>
          <a href="/en/action/omniscient-reader/list?title_no=2154&page=2"><span>2</span></a>
          <a href="/en/action/omniscient-reader/list?title_no=2154&page=3"><span>3</span></a>
          <a href="/en/action/omniscient-reader/list?title_no=2154&page=11" class=pg_next><em>Next Page</em></a>
        </div>
        """
        self.assertEqual(adapter._pagination_pages_from_html(html), [2, 3, 11])
        self.assertTrue(adapter._has_next_page_group(html))

    def test_wordpress_chapter_parser_handles_volume_chapter_paths(self) -> None:
        adapter = GDScansAdapter(delay_seconds=0)
        self.assertEqual(
            adapter._chapter_numbers_from_series_path("/manga/monster/volume-1/ch-1-1", "/manga/monster"),
            {1.0},
        )
        self.assertEqual(
            adapter._chapter_numbers_from_series_path("/manga/monster/volume-1/ch-1-2", "/manga/monster"),
            {2.0},
        )
        self.assertEqual(
            adapter._chapter_numbers_from_series_path("/manga/monster/volume-2/ch-2-12.5", "/manga/monster"),
            {12.5},
        )
        self.assertEqual(
            adapter._chapter_numbers_from_series_path("/manga/other-series/volume-1/ch-1-99", "/manga/monster"),
            set(),
        )

    def test_wordpress_chapter_parser_handles_split_chapter_slugs(self) -> None:
        adapter = GDScansAdapter(delay_seconds=0)
        self.assertEqual(
            adapter._chapter_numbers_from_series_path("/manga/series/chapter-55-2", "/manga/series"),
            {55.2},
        )
        self.assertEqual(
            adapter._chapter_numbers_from_series_path("/manga/series/chapter-13-5", "/manga/series"),
            {13.5},
        )

    def test_weebdex_flattens_alt_titles(self) -> None:
        adapter = WeebDexAdapter(delay_seconds=0)
        self.assertEqual(
            adapter._flatten_alt_titles(
                {"en": ["One-Punch Man", "OPM"], "ja-ro": ["Wanpanman"], "extra": "One Punch-Man"}
            ),
            ["One-Punch Man", "OPM", "Wanpanman", "One Punch-Man"],
        )

    def test_weebdex_aggregate_parser_ignores_non_numeric_chapters(self) -> None:
        adapter = WeebDexAdapter(delay_seconds=0)
        numbers = adapter._chapter_numbers_from_aggregate(
            {
                "chapters": [
                    {"chapter": "206"},
                    {"chapter": "205.5"},
                    {"chapter": "special"},
                    {"chapter": ""},
                    {"chapter": None},
                ]
            }
        )
        self.assertEqual(numbers, [205.5, 206.0])


if __name__ == "__main__":
    unittest.main()
