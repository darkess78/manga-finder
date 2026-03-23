from __future__ import annotations

from urllib.parse import urlparse

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class WeebDexAdapter(SiteAdapter):
    name = "WeebDex"
    base_url = "https://weebdex.com"
    search_url = f"{base_url}/search/simple"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(
            self.search_url,
            params={"location": "main"},
            data={"text": query},
            method="POST",
            headers={"HX-Request": "true", "Referer": self.base_url},
        )
        return self._matches_from_html(
            html,
            selectors=(".search-item a", "a[href*='/series/']"),
            href_contains=("/series/",),
            disallow_tokens=("/full-chapter-list", "/chapter/"),
        )

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        path = urlparse(match.url).path.rstrip("/")
        if not path:
            return []

        chapter_html = self._request(
            f"{self.base_url}{path}/full-chapter-list",
            headers={"HX-Request": "true", "Referer": match.url},
        )
        numbers = self._extract_chapter_numbers_from_html(
            chapter_html,
            selectors=("a", "li", ".chapter", ".chapter-item"),
        )
        if numbers:
            return numbers

        page_html = self._request(match.url, headers={"Referer": self.base_url})
        return self._extract_chapter_numbers_from_html(
            page_html,
            selectors=("a", "li", ".chapter", ".chapter-item"),
        )
