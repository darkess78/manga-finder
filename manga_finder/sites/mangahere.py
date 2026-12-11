from __future__ import annotations

import re

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class MangaHereAdapter(SiteAdapter):
    name = "MangaHere"
    base_url = "https://www.mangahere.cc"
    search_url = f"{base_url}/search"

    def _default_cookies(self) -> dict[str, str]:
        return {"isAdult": "1"}

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(self.search_url, params={"title": query})
        if "window.location.replace(" in html and "Loading..." in html:
            raise RuntimeError("MangaHere search is blocked by redirect/challenge")

        soup = self._make_soup(html)
        matches: list[SeriesMatch] = []
        seen: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href", "").strip()
            if not re.fullmatch(r"/manga/[^/]+/?", href):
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
            template_numbers = self._extract_chapter_numbers_from_html(
                template_html,
                selectors=(".detail-main-list a", "#chapterlist a", "a[href*='/c']"),
            )
            if template_numbers:
                return sorted(set(template_numbers))

        fallback_numbers = self._extract_chapter_numbers_from_html(
            page_html,
            selectors=(".detail-main-list a", "#chapterlist a", "a[href*='/c']"),
        )
        return sorted(set(fallback_numbers))
