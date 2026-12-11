from __future__ import annotations

import re

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class MangaBuddyAdapter(SiteAdapter):
    name = "MangaBuddy"
    base_url = "https://mangabuddy.com"
    search_url = f"{base_url}/api/manga/search"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(
            self.search_url,
            params={"q": query},
            headers={"X-Requested-With": "XMLHttpRequest", "Referer": f"{self.base_url}/search"},
        )
        soup = self._make_soup(html)
        matches: list[SeriesMatch] = []
        seen: set[str] = set()

        for anchor in soup.select(".novel__item a[href]"):
            href = anchor.get("href", "").strip()
            if not href or href.startswith("/search"):
                continue
            if not re.fullmatch(r"/[^/]+/?", href):
                continue
            url = self._absolute_url(href)
            if url in seen:
                continue
            title = anchor.get("title") or anchor.get_text(" ", strip=True)
            if not title:
                continue
            seen.add(url)
            matches.append(SeriesMatch(site=self.name, matched_title=title.strip(), url=url))

        return matches

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        page_html = self._request(match.url, headers={"Referer": self.base_url})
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
            hidden_numbers = self._extract_chapter_numbers_from_html(
                hidden_html,
                selectors=(".chapter-item a", ".chapter-list a", "a[href*='/chapter-']"),
            )
            if hidden_numbers:
                return sorted(set(hidden_numbers))

        fallback_numbers = self._extract_chapter_numbers_from_html(
            page_html,
            selectors=(".chapter-list a", ".chapter-item a", "a[href*='/chapter-']"),
        )
        return sorted(set(fallback_numbers))
