from __future__ import annotations

import re
from urllib.parse import urlparse

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class AsuraScansAdapter(SiteAdapter):
    name = "AsuraScans"
    base_url = "https://asurascans.com"
    api_base_url = "https://api.asurascans.com"
    search_url = f"{api_base_url}/api/search"

    def _matches_from_search_payload(self, payload: object) -> list[SeriesMatch]:
        if not isinstance(payload, dict):
            return []

        raw_items = payload.get("data")
        if not isinstance(raw_items, list):
            return []

        matches: list[SeriesMatch] = []
        seen: set[str] = set()
        for item in raw_items:
            if not isinstance(item, dict):
                continue

            title = str(item.get("title", "")).strip()
            public_url = str(item.get("public_url", "")).strip()
            slug = str(item.get("slug", "")).strip()
            if not public_url and slug:
                public_url = f"/comics/{slug}"
            if not title or not public_url:
                continue

            url = self._absolute_url(public_url)
            if url in seen:
                continue
            seen.add(url)

            alt_titles = item.get("alt_titles")
            if isinstance(alt_titles, list):
                normalized_alt_titles = [str(value).strip() for value in alt_titles if str(value).strip()]
            else:
                normalized_alt_titles = []

            matches.append(
                SeriesMatch(
                    site=self.name,
                    matched_title=title,
                    url=url,
                    metadata={"alt_titles": normalized_alt_titles},
                )
            )
        return matches

    def _chapter_numbers_from_series_html(self, html: str, series_url: str) -> list[float]:
        series_path = urlparse(series_url).path.rstrip("/")
        if not series_path:
            return []

        chapter_prefix = f"{series_path}/chapter/"
        numbers: set[float] = set()

        for href in re.findall(r'href="([^"]+)"', html):
            absolute = self._absolute_url(href)
            path = urlparse(absolute).path.rstrip("/")
            if not path.startswith(chapter_prefix):
                continue

            match = re.search(r"/chapter/(\d+(?:\.\d+)?)(?:/)?$", path)
            if not match:
                continue
            try:
                numbers.add(float(match.group(1)))
            except ValueError:
                continue

        return sorted(numbers)

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        if len(re.sub(r"\s+", "", query)) < 3:
            return []

        payload = self._request_json(
            self.search_url,
            params={"q": query},
            headers={"Referer": self.base_url, "Origin": self.base_url, "Accept": "application/json"},
        )
        return self._matches_from_search_payload(payload)

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        html = self._request(match.url, headers={"Referer": self.base_url})
        return self._chapter_numbers_from_series_html(html, match.url)
