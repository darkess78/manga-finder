from __future__ import annotations

import math
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class WebtoonsAdapter(SiteAdapter):
    name = "Webtoons"
    base_url = "https://www.webtoons.com"
    search_url = f"{base_url}/en/search"

    def _list_page_url(self, url: str, page: int) -> str:
        parsed = urlparse(url)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        if page <= 1:
            query.pop("page", None)
        else:
            query["page"] = str(page)
        return urlunparse(parsed._replace(query=urlencode(query)))

    def _episode_numbers_from_html(self, html: str) -> list[float]:
        numbers: set[float] = set()
        for value in re.findall(r'data-episode-no=["\'](\d+(?:\.\d+)?)["\']', html):
            try:
                numbers.add(float(value))
            except ValueError:
                continue
        return sorted(numbers)

    def _pagination_pages_from_html(self, html: str) -> list[int]:
        pages = {int(value) for value in re.findall(r"[?&]page=(\d+)", html)}
        return sorted(pages)

    def _has_next_page_group(self, html: str) -> bool:
        return 'class=pg_next' in html or 'class="pg_next"' in html

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(self.search_url, params={"keyword": query}, headers={"Referer": f"{self.base_url}/en/"})
        soup = self._make_soup(html)

        matches: list[SeriesMatch] = []
        seen: set[str] = set()
        for anchor in soup.select("a.link._card_item[href*='/list?title_no=']"):
            absolute = anchor.get("href", "").strip()
            if not absolute or absolute in seen:
                continue

            title_node = anchor.select_one(".title")
            title = title_node.get_text(" ", strip=True) if title_node else anchor.get_text(" ", strip=True)
            if not title:
                continue

            seen.add(absolute)
            matches.append(SeriesMatch(site=self.name, matched_title=title, url=absolute))

        return matches

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        numbers: set[float] = set()
        current_page = 1

        while True:
            page_url = self._list_page_url(match.url, current_page)
            html = self._request(page_url, headers={"Referer": f"{self.base_url}/en/"})
            page_numbers = self._episode_numbers_from_html(html)
            if not page_numbers:
                break

            before = len(numbers)
            numbers.update(page_numbers)
            if len(numbers) == before:
                break
            if min(page_numbers) <= 1:
                break

            visible_pages = self._pagination_pages_from_html(html)
            max_visible_page = max([current_page, *visible_pages], default=current_page)
            if self._has_next_page_group(html):
                max_visible_page = max(max_visible_page, int(math.ceil(max(page_numbers) / 10.0)))

            next_page = current_page + 1
            if next_page > max_visible_page:
                break
            current_page = next_page

        return sorted(numbers)
