from __future__ import annotations

import re
from urllib.parse import urlparse

from ..models import MangaInput, SeriesMatch
from .base import SiteAdapter


class WordPressMangaAdapter(SiteAdapter):
    search_params: dict[str, object] = {"post_type": "wp-manga"}
    chapter_ajax_methods: tuple[str, ...] = ("GET",)

    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        params = {"s": query}
        params.update(self.search_params)
        html = self._request(self.base_url, params=params, headers={"Referer": self.base_url})
        soup = self._make_soup(html)

        matches: dict[str, SeriesMatch] = {}
        for anchor in soup.find_all("a", href=True):
            absolute = self._absolute_url(anchor["href"])
            path = urlparse(absolute).path.rstrip("/")
            if not re.fullmatch(r"/manga/[^/]+", path):
                continue

            title = anchor.get("title") or anchor.get_text(" ", strip=True)
            if not title:
                image = anchor.find("img")
                if image:
                    title = image.get("alt") or ""
            title = re.sub(r"\s+", " ", title).strip(" -")
            if not title:
                title = self._display_title_from_href(absolute)
            if not title:
                continue

            existing = matches.get(absolute)
            candidate = SeriesMatch(site=self.name, matched_title=title, url=absolute)
            if existing is None or len(candidate.matched_title) > len(existing.matched_title):
                matches[absolute] = candidate

        return list(matches.values())

    def _chapter_numbers_from_series_path(self, path: str, series_path: str) -> set[float]:
        normalized = path.rstrip("/")
        if series_path and not normalized.startswith(f"{series_path}/"):
            return set()

        numbers: set[float] = set()
        split_match = re.search(r"/chapter[-/](\d+)-(\d+)(?:/|$)", normalized, flags=re.IGNORECASE)
        if split_match:
            major = int(split_match.group(1))
            minor_text = split_match.group(2)
            minor = int(minor_text) / (10 ** len(minor_text))
            numbers.add(major + minor)

        patterns = (
            r"/chapter[-/](\d+(?:\.\d+)?)(?:/|$)",
            r"/c(\d+(?:\.\d+)?)(?:/|$)",
            r"/ch-(?:\d+-)?(\d+(?:\.\d+)?)(?:/|$)",
        )
        for pattern in patterns:
            for match in re.finditer(pattern, normalized, flags=re.IGNORECASE):
                if split_match and match.group(0).lower().startswith("/chapter"):
                    continue
                try:
                    numbers.add(float(match.group(1)))
                except ValueError:
                    continue
        return numbers

    def _chapter_numbers_from_series_html(self, html: str, match_url: str) -> list[float]:
        soup = self._make_soup(html)
        series_path = urlparse(match_url).path.rstrip("/")
        numbers: set[float] = set()

        for anchor in soup.find_all("a", href=True):
            absolute = self._absolute_url(anchor["href"])
            path = urlparse(absolute).path.rstrip("/")
            if not path or path == series_path:
                continue

            numbers.update(self._chapter_numbers_from_series_path(path, series_path))
            numbers.update(self._extract_chapter_numbers_from_text(anchor.get_text(" ", strip=True)))

        return sorted(numbers)

    def _request_ajax_chapter_html(self, match_url: str) -> str:
        ajax_url = f"{match_url.rstrip('/')}/ajax/chapters/"
        last_error: Exception | None = None

        for method in self.chapter_ajax_methods:
            try:
                request_kwargs = {
                    "headers": {"Referer": match_url, "X-Requested-With": "XMLHttpRequest"},
                    "method": method,
                }
                if method.upper() == "POST":
                    request_kwargs["data"] = {}
                return self._request(ajax_url, **request_kwargs)
            except Exception as exc:
                last_error = exc

        if last_error is not None:
            raise last_error
        return ""

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        html = self._request(match.url, headers={"Referer": self.base_url})
        numbers = self._chapter_numbers_from_series_html(html, match.url)
        if numbers:
            return numbers

        try:
            ajax_html = self._request_ajax_chapter_html(match.url)
        except Exception:
            ajax_html = ""

        numbers = self._chapter_numbers_from_series_html(ajax_html, match.url)
        if numbers:
            return numbers

        return self._extract_chapter_numbers_from_html(
            ajax_html or html,
            selectors=(".wp-manga-chapter a", ".listing-chapters_wrap a", ".chapter-item a", "a[href*='chapter-']"),
        )
