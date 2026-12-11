from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class FlameComicsAdapter(SiteAdapter):
    name = "FlameComics"
    base_url = "https://flamecomics.xyz"
    search_url = f"{base_url}/browse"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(self.search_url, params={"search": query}, headers={"Referer": self.base_url})
        soup = self._make_soup(html)

        matches: dict[str, SeriesMatch] = {}
        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if not re.fullmatch(r"/series/\d+", href):
                continue

            title = re.sub(r"\s+", " ", " ".join(anchor.stripped_strings)).strip(" -")
            if not title or (title.isupper() and len(title) <= 3):
                continue

            absolute = self._absolute_url(href)
            existing = matches.get(absolute)
            candidate = SeriesMatch(site=self.name, matched_title=title, url=absolute)
            if existing is None or len(candidate.matched_title) > len(existing.matched_title):
                matches[absolute] = candidate

        return list(matches.values())

    def _series_id_from_url(self, url: str) -> str:
        match = re.search(r"/series/(\d+)", urlparse(url).path)
        return match.group(1) if match else ""

    def _chapter_numbers_from_json_ld(self, html: str) -> list[float]:
        numbers: set[float] = set()

        for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            raw = raw.strip()
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue

            items = payload if isinstance(payload, list) else [payload]
            for item in items:
                if not isinstance(item, dict):
                    continue
                parts = item.get("hasPart")
                if not isinstance(parts, list):
                    continue
                for part in parts:
                    if not isinstance(part, dict):
                        continue
                    value = str(part.get("position", "")).strip()
                    if not value:
                        continue
                    try:
                        numbers.add(float(value))
                    except ValueError:
                        continue

        return sorted(numbers)

    def _chapter_numbers_from_page_data(self, html: str, match_url: str) -> list[float]:
        series_id = self._series_id_from_url(match_url)
        if not series_id:
            return []

        numbers: set[float] = set()
        pattern = rf'"series_id"\s*:\s*{series_id}\s*,\s*"chapter"\s*:\s*"(\d+(?:\.\d+)?)"'
        for value in re.findall(pattern, html):
            try:
                numbers.add(float(value))
            except ValueError:
                continue
        return sorted(numbers)

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        html = self._request(match.url, headers={"Referer": self.base_url})
        numbers = self._chapter_numbers_from_page_data(html, match.url)
        if numbers:
            return numbers

        numbers = self._chapter_numbers_from_json_ld(html)
        if numbers:
            return numbers

        return self._extract_chapter_numbers_from_html(
            html,
            selectors=("a[href^='/series/']", ".mantine-Anchor-root", "a"),
        )
