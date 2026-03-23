from __future__ import annotations

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class MangaHereAdapter(SiteAdapter):
    name = "MangaHere"
    base_url = "https://mangahere.net"
    search_url = f"{base_url}/search"

    def _default_cookies(self) -> dict[str, str]:
        return {"isAdult": "1"}

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(self.search_url, params={"title": query})
        matches = self._matches_from_html(
            html,
            selectors=(".search_list a", ".search-result a", "a[href*='/manga/']"),
            href_contains=("/manga/",),
            disallow_tokens=("/chapter/",),
        )
        if matches:
            return matches
        fallback_html = self._request(self.search_url, params={"query": query})
        return self._matches_from_html(
            fallback_html,
            selectors=(".search_list a", ".search-result a", "a[href*='/manga/']"),
            href_contains=("/manga/",),
            disallow_tokens=("/chapter/",),
        )

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        page_html = self._request(match.url, headers={"Referer": self.base_url})
        numbers = self._extract_chapter_numbers_from_html(
            page_html,
            selectors=("a", "li", ".detail-main-list a", "#chapterlist a"),
        )

        comic_id = self._find_first_match(
            page_html,
            (
                r"comicid\s*[:=]\s*['\"]?(\d+)",
                r"/template-(\d+)-s\d+/",
                r"data-cid=['\"]?(\d+)",
            ),
        )
        if comic_id:
            template_html = self._request(
                f"{self.base_url}/template-{comic_id}-s2/",
                headers={"Referer": match.url},
            )
            numbers.extend(
                self._extract_chapter_numbers_from_html(
                    template_html,
                    selectors=("a", "li", "#chapterlist a"),
                )
            )

        return sorted(set(numbers))
