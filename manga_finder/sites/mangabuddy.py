from __future__ import annotations

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class MangaBuddyAdapter(SiteAdapter):
    name = "MangaBuddy"
    base_url = "https://mangabuddy.com"
    search_url = f"{base_url}/search"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(self.search_url, params={"search": query})
        return self._matches_from_html(
            html,
            selectors=(".buddy-search a", ".book-item a", "a[href*='/manga/']"),
            href_contains=("/manga/",),
            disallow_tokens=("/chapter/", "/read/"),
        )

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        page_html = self._request(match.url, headers={"Referer": self.base_url})
        numbers = self._extract_chapter_numbers_from_html(
            page_html,
            selectors=("a", "li", ".chapter-list a", ".chapter-item a"),
        )

        book_id = self._find_first_match(
            page_html,
            (
                r"bookId\s*[:=]\s*['\"]?(\d+)",
                r"data-book-id=['\"]?(\d+)",
                r"/api/manga/(\d+)/chapters",
            ),
        )
        if book_id:
            hidden_html = self._request(
                f"{self.base_url}/api/manga/{book_id}/chapters",
                params={"source": "detail"},
                headers={"Referer": match.url, "X-Requested-With": "XMLHttpRequest"},
            )
            numbers.extend(
                self._extract_chapter_numbers_from_html(
                    hidden_html,
                    selectors=("a", "li", ".chapter-item a"),
                )
            )

        return sorted(set(numbers))
