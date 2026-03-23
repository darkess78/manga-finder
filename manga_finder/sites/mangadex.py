from __future__ import annotations

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class MangaDexAdapter(SiteAdapter):
    name = "MangaDex"
    base_url = "https://mangadex.org"
    api_base_url = "https://api.mangadex.org"
    search_url = f"{api_base_url}/manga"
    chapter_url = f"{api_base_url}/chapter"

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        payload = self._request_json(
            self.search_url,
            params={
                "title": query,
                "limit": 10,
                "order[relevance]": "desc",
                "contentRating[]": ["safe", "suggestive", "erotica", "pornographic"],
            },
        )
        results: list[SeriesMatch] = []
        for item in payload.get("data", []):
            attributes = item.get("attributes", {})
            title_map = attributes.get("title", {})
            matched_title = title_map.get("en") or next(iter(title_map.values()), "")
            alt_titles: list[str] = []
            for alt_title in attributes.get("altTitles", []):
                if isinstance(alt_title, dict):
                    alt_titles.extend(str(value) for value in alt_title.values() if value)
            manga_id = item.get("id", "")
            if not matched_title or not manga_id:
                continue
            results.append(
                SeriesMatch(
                    site=self.name,
                    matched_title=matched_title,
                    url=f"{self.base_url}/title/{manga_id}",
                    metadata={"manga_id": manga_id, "alt_titles": alt_titles},
                )
            )
        return results

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        manga_id = str(match.metadata.get("manga_id", "")).strip()
        if not manga_id:
            return []

        numbers: set[float] = set()
        offset = 0
        languages: list[list[str] | None] = [["en"], None]

        for translated_languages in languages:
            while True:
                params: dict[str, object] = {
                    "manga": manga_id,
                    "limit": 100,
                    "offset": offset,
                    "order[chapter]": "asc",
                }
                if translated_languages:
                    params["translatedLanguage[]"] = translated_languages

                payload = self._request_json(self.chapter_url, params=params)
                batch = payload.get("data", [])
                for item in batch:
                    chapter_value = item.get("attributes", {}).get("chapter")
                    if chapter_value in (None, ""):
                        continue
                    try:
                        numbers.add(float(chapter_value))
                    except ValueError:
                        continue

                total = int(payload.get("total", 0))
                offset += len(batch)
                if not batch or offset >= total:
                    break

            if numbers:
                break
            offset = 0

        return sorted(numbers)
