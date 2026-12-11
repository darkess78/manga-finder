from __future__ import annotations

import re
from urllib.parse import urlparse

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class RizzFablesAdapter(SiteAdapter):
    name = "RizzFables"
    base_url = "https://rizzfables.com"
    search_url = base_url

    def _clean_title(self, raw_title: str, url: str) -> str:
        title = re.sub(r"\s+", " ", (raw_title or "").strip()).strip(" -")
        title = re.sub(r"\s+Chapter\s+\d+(?:\.\d+)?$", "", title, flags=re.IGNORECASE)
        if title.lower() in {"ongoing", "completed", "hiatus", "view all", "view"}:
            title = ""
        if title:
            return title

        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        slug = re.sub(r"^[a-z0-9]+-", "", slug)
        slug = slug.replace("-", " ")
        return re.sub(r"\s+", " ", slug).strip()

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        html = self._request(self.search_url, params={"s": query}, headers={"Referer": self.base_url})
        soup = self._make_soup(html)

        matches: dict[str, SeriesMatch] = {}
        for anchor in soup.find_all("a", href=True):
            absolute = self._absolute_url(anchor["href"])
            path = urlparse(absolute).path.rstrip("/")
            if not re.fullmatch(r"/series/[^/]+", path):
                continue

            title = self._clean_title(" ".join(anchor.stripped_strings), absolute)
            if not title:
                continue

            existing = matches.get(absolute)
            candidate = SeriesMatch(site=self.name, matched_title=title, url=absolute)
            if existing is None or len(candidate.matched_title) < len(existing.matched_title):
                matches[absolute] = candidate
            elif existing is None:
                matches[absolute] = candidate

        return list(matches.values())

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        html = self._request(match.url, headers={"Referer": self.base_url})
        numbers: set[float] = set()

        for href in re.findall(r'href="([^"]+)"', html):
            absolute = self._absolute_url(href)
            path = urlparse(absolute).path
            chapter_match = re.search(r"/chapter/[^/]*?chapter-(\d+(?:\.\d+)?)", path, flags=re.IGNORECASE)
            if not chapter_match:
                continue
            try:
                numbers.add(float(chapter_match.group(1)))
            except ValueError:
                continue

        return sorted(numbers)
