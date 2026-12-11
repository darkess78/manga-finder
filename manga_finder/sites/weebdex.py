from __future__ import annotations

import re
from typing import Any

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class WeebDexAdapter(SiteAdapter):
    name = "WeebDex"
    base_url = "https://weebdex.org"
    api_base_url = "https://api.weebdex.org"
    search_url = f"{api_base_url}/manga"

    def _flatten_alt_titles(self, raw_alt_titles: object) -> list[str]:
        titles: list[str] = []
        if isinstance(raw_alt_titles, dict):
            values = raw_alt_titles.values()
        elif isinstance(raw_alt_titles, list):
            values = raw_alt_titles
        else:
            values = ()

        for value in values:
            if isinstance(value, list):
                titles.extend(str(item).strip() for item in value if str(item).strip())
            elif value:
                title = str(value).strip()
                if title:
                    titles.append(title)

        return list(dict.fromkeys(titles))

    def _manga_id_from_match(self, match: SeriesMatch) -> str:
        manga_id = str(match.metadata.get("manga_id", "")).strip()
        if manga_id:
            return manga_id

        url_match = re.search(r"/title/([^/?#]+)", match.url)
        return url_match.group(1) if url_match else ""

    def _chapter_numbers_from_aggregate(self, payload: dict[str, Any]) -> list[float]:
        numbers: set[float] = set()
        for item in payload.get("chapters", []):
            if not isinstance(item, dict):
                continue
            chapter_value = str(item.get("chapter", "")).strip()
            if not chapter_value:
                continue
            try:
                numbers.add(float(chapter_value))
            except ValueError:
                continue
        return sorted(numbers)

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        payload = self._request_json(
            self.search_url,
            params={"title": query, "limit": 50},
            headers={"Referer": f"{self.base_url}/search"},
        )

        matches: list[SeriesMatch] = []
        for item in payload.get("data", []):
            if not isinstance(item, dict):
                continue

            manga_id = str(item.get("id", "")).strip()
            matched_title = str(item.get("title", "")).strip()
            if not manga_id or not matched_title:
                continue

            matches.append(
                SeriesMatch(
                    site=self.name,
                    matched_title=matched_title,
                    url=f"{self.base_url}/title/{manga_id}",
                    metadata={
                        "manga_id": manga_id,
                        "alt_titles": self._flatten_alt_titles(item.get("alt_titles")),
                    },
                )
            )

        return matches

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        manga_id = self._manga_id_from_match(match)
        if not manga_id:
            return []

        aggregate = self._request_json(
            f"{self.search_url}/{manga_id}/aggregate",
            headers={"Referer": match.url},
        )
        return self._chapter_numbers_from_aggregate(aggregate if isinstance(aggregate, dict) else {})
