from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse

from ..chapters import analyze_chapter_coverage, clean_chapter_numbers, find_missing_integer_chapters
from ..matching import score_title_match, title_search_variants
from ..models import ChapterScanResult, MangaInput, SeriesMatch


class SiteAdapter(ABC):
    name = "Site"
    base_url = ""
    search_url = ""
    minimum_match_confidence = 55.0

    def __init__(self, delay_seconds: float = 0.5) -> None:
        self.delay_seconds = max(float(delay_seconds), 0.0)
        self._last_request_at = 0.0

    def _default_headers(self) -> dict[str, str]:
        return {
            "User-Agent": "manga-finder/0.1 (+https://example.invalid)",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _default_cookies(self) -> dict[str, str]:
        return {}

    def _request(
        self,
        url: str,
        *,
        params: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
        data: dict[str, object] | bytes | None = None,
        method: str = "GET",
        cookies: dict[str, str] | None = None,
        timeout: int = 10,
    ) -> str:
        if self.delay_seconds > 0 and self._last_request_at:
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.delay_seconds:
                time.sleep(self.delay_seconds - elapsed)

        merged_headers = self._default_headers()
        if headers:
            merged_headers.update(headers)

        merged_cookies = self._default_cookies()
        if cookies:
            merged_cookies.update(cookies)
        if merged_cookies:
            merged_headers["Cookie"] = "; ".join(f"{key}={value}" for key, value in merged_cookies.items())

        from ..requests import _request as _req

        response = _req(
            url,
            params=params,
            headers=merged_headers,
            data=data,
            method=method,
            timeout=timeout,
        )
        self._last_request_at = time.monotonic()
        return response

    def _request_json(self, url: str, **kwargs: Any) -> dict[str, Any] | list[Any]:
        body = self._request(url, **kwargs)
        if not body:
            return {}
        return json.loads(body)

    def _make_soup(self, html: str):
        try:
            from bs4 import BeautifulSoup
        except ImportError as exc:
            raise RuntimeError("beautifulsoup4 is required to scan sites; install project dependencies first") from exc

        try:
            return BeautifulSoup(html or "", "lxml")
        except Exception:
            return BeautifulSoup(html or "", "html.parser")

    def _absolute_url(self, href: str) -> str:
        return urljoin(self.base_url, href)

    def _display_title_from_href(self, href: str) -> str:
        slug = urlparse(href).path.rstrip("/").split("/")[-1]
        slug = slug.replace("-", " ").replace("_", " ").strip()
        return re.sub(r"\s+", " ", slug).strip()

    def _matches_from_html(
        self,
        html: str,
        *,
        selectors: Iterable[str] = (),
        href_contains: Iterable[str] = (),
        disallow_tokens: Iterable[str] = (),
    ) -> list[SeriesMatch]:
        soup = self._make_soup(html)
        matches: dict[str, SeriesMatch] = {}

        def add_match(href: str, raw_title: str) -> None:
            if not href:
                return
            absolute = self._absolute_url(href)
            if href_contains and not any(token in absolute for token in href_contains):
                return
            if any(token in absolute for token in disallow_tokens):
                return
            title = re.sub(r"\s+", " ", (raw_title or "").strip()).strip(" -")
            if not title:
                title = self._display_title_from_href(absolute)
            if not title:
                return
            existing = matches.get(absolute)
            candidate = SeriesMatch(site=self.name, matched_title=title, url=absolute)
            if existing is None or len(candidate.matched_title) > len(existing.matched_title):
                matches[absolute] = candidate

        for selector in selectors:
            for anchor in soup.select(selector):
                href = anchor.get("href")
                if not href:
                    continue
                raw_title = anchor.get_text(" ", strip=True)
                if not raw_title:
                    raw_title = anchor.get("title") or ""
                if not raw_title:
                    image = anchor.find("img")
                    if image:
                        raw_title = image.get("alt") or ""
                add_match(href, raw_title)

        if not matches:
            for anchor in soup.find_all("a", href=True):
                raw_title = anchor.get_text(" ", strip=True) or anchor.get("title") or ""
                add_match(anchor["href"], raw_title)

        return list(matches.values())

    def _extract_chapter_numbers_from_text(self, text: str) -> list[float]:
        cleaned = re.sub(r"\s+", " ", (text or "").strip())
        if not cleaned:
            return []

        patterns = (
            r"(?i)\b(?:chapter|chap(?:ter)?|ch|episode|ep|mag(?:azine)? version|version)\.?\s*#?\s*(\d+(?:\.\d+)?)\b",
            r"(?i)\b(\d+(?:\.\d+)?)\s*(?:chapter|chap(?:ter)?|episode|ep|version)\b",
        )

        numbers: list[float] = []
        for pattern in patterns:
            for match in re.finditer(pattern, cleaned):
                try:
                    numbers.append(float(match.group(1)))
                except ValueError:
                    continue
        return numbers

    def _extract_chapter_numbers_from_html(
        self,
        html: str,
        *,
        selectors: Iterable[str] = (),
    ) -> list[float]:
        soup = self._make_soup(html)
        elements: list[Any] = []
        for selector in selectors:
            elements.extend(soup.select(selector))
        if not elements:
            elements.extend(soup.find_all(["a", "li", "button", "span"]))

        numbers: set[float] = set()
        for element in elements:
            text = element.get_text(" ", strip=True)
            href = element.get("href", "") if getattr(element, "name", "") == "a" else ""
            raw = f"{text} {href}".strip()
            if not raw:
                continue
            if not re.search(
                r"(?i)\b(?:chapter|chap(?:ter)?|ch|episode|ep|mag(?:azine)? version|version)\b|/chapter|/c\d|ch-",
                raw,
            ):
                continue
            numbers.update(self._extract_chapter_numbers_from_text(raw))
        return sorted(numbers)

    def _find_first_match(self, text: str, patterns: Iterable[str]) -> str:
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                return match.group(1)
        return ""

    def _candidate_titles(self, match: SeriesMatch) -> list[str]:
        titles = [match.matched_title]
        extra_titles = match.metadata.get("alt_titles", [])
        if isinstance(extra_titles, list):
            titles.extend(str(title) for title in extra_titles if title)
        elif extra_titles:
            titles.append(str(extra_titles))
        return [title for title in titles if title]

    def _enrich_candidate(self, entry: MangaInput, candidate: SeriesMatch) -> SeriesMatch:
        scores = [score_title_match(entry, candidate_title) for candidate_title in self._candidate_titles(candidate)]
        confidence = max(scores or [0.0])
        return SeriesMatch(
            site=self.name,
            matched_title=candidate.matched_title,
            url=candidate.url,
            confidence=round(confidence, 2),
            notes=candidate.notes,
            metadata=dict(candidate.metadata),
        )

    def _scored_candidates(self, entry: MangaInput) -> list[SeriesMatch]:
        variants = title_search_variants(entry.title) or [entry.title]
        deduped: dict[str, SeriesMatch] = {}

        def record_candidates(query: str) -> None:
            for candidate in self.search(query, entry):
                enriched = self._enrich_candidate(entry, candidate)
                key = enriched.url or enriched.matched_title.lower()
                current = deduped.get(key)
                if current is None or enriched.confidence > current.confidence:
                    deduped[key] = enriched

        record_candidates(variants[0])
        if not deduped:
            for query in variants[1:]:
                record_candidates(query)
                if any(match.confidence >= 95.0 for match in deduped.values()):
                    break

        return sorted(deduped.values(), key=lambda match: match.confidence, reverse=True)

    def _confidence_label(self, score: float) -> str:
        if score >= 90:
            return "high_confidence"
        if score >= 75:
            return "medium_confidence"
        if score >= 55:
            return "low_confidence"
        return "suspect_match"

    def _build_result(
        self,
        entry: MangaInput,
        match: SeriesMatch | None,
        chapter_numbers: Iterable[float] = (),
        *,
        notes: Iterable[str] = (),
    ) -> ChapterScanResult:
        if match is None:
            note_parts = [part for part in notes if part]
            if not note_parts:
                note_parts.append("no plausible title match found")
            return ChapterScanResult(
                input_title=entry.title,
                input_author=entry.author,
                input_artist=entry.artist,
                site=self.name,
                confidence_label="suspect_match",
                coverage_status="no_match",
                suspect_match=True,
                notes="; ".join(dict.fromkeys(note_parts)),
            )

        cleaned_chapters = clean_chapter_numbers(list(chapter_numbers))
        confidence_label = self._confidence_label(match.confidence)
        suspect_match = confidence_label == "suspect_match"
        note_parts = [part for part in notes if part]
        if match.notes:
            note_parts.append(match.notes)

        missing_chapters: list[float] = []
        coverage_status = "no_chapters"

        if cleaned_chapters:
            analysis = analyze_chapter_coverage(cleaned_chapters)
            note_parts.append(
                f"{analysis.integer_count} integer chapters across {analysis.min_chapter}-{analysis.max_chapter}"
            )
            if analysis.decimal_count:
                note_parts.append(f"{analysis.decimal_count} decimal/special-style labels also present")
            if analysis.decimal_heavy:
                note_parts.append("decimal/special chapter labels are common; gap inference is conservative")

            tiny_early_sample = analysis.implied_integer_count < 5 and analysis.max_chapter <= 5

            if analysis.split_chapter_heavy:
                coverage_status = "split_chapter_coverage"
                note_parts.append("split/decimal-heavy chapter list; gap inference suppressed")
            elif analysis.starts_late:
                coverage_status = "partial_coverage"
                note_parts.append(f"visible sequence starts late at chapter {analysis.min_chapter}")
            elif tiny_early_sample:
                coverage_status = "partial_coverage"
                note_parts.append("very small early chapter sample; overall coverage unclear")
            elif analysis.fragmented_archive:
                coverage_status = "fragmented_archive"
                contiguous_end = analysis.min_chapter + analysis.contiguous_prefix_count - 1
                note_parts.append(
                    f"discontinuous archive: contiguous run through chapter {contiguous_end}, then a later {analysis.largest_gap}-chapter gap"
                )
            elif analysis.span >= 25 and analysis.coverage_ratio < 0.35:
                coverage_status = "sparse_coverage"
            elif analysis.coverage_ratio >= 0.9 and analysis.integer_count >= 10 and analysis.max_chapter >= 10:
                coverage_status = "dense_coverage"
            elif analysis.coverage_ratio >= 0.6:
                coverage_status = "moderate_coverage"
            else:
                coverage_status = "partial_coverage"

            can_infer_gaps = (
                not suspect_match
                and coverage_status in {"dense_coverage", "moderate_coverage"}
                and not analysis.decimal_heavy
                and not analysis.fragmented_archive
            )
            if can_infer_gaps:
                missing_chapters = find_missing_integer_chapters(cleaned_chapters)
                if missing_chapters:
                    note_parts.append(f"{len(missing_chapters)} integer gap(s) inferred")
            elif coverage_status in {"partial_coverage", "sparse_coverage", "fragmented_archive"} or analysis.decimal_heavy:
                if coverage_status == "fragmented_archive":
                    note_parts.append("missing-chapter inference suppressed due to fragmented archive")
                elif analysis.decimal_heavy and coverage_status not in {"partial_coverage", "sparse_coverage"}:
                    note_parts.append("missing-chapter inference suppressed due to decimal-heavy numbering")
                else:
                    note_parts.append("missing-chapter inference suppressed due to partial coverage")
        else:
            note_parts.append("no numeric chapters found")

        return ChapterScanResult(
            input_title=entry.title,
            input_author=entry.author,
            input_artist=entry.artist,
            site=self.name,
            matched_title=match.matched_title,
            matched_url=match.url,
            match_confidence=match.confidence,
            confidence_label=confidence_label,
            coverage_status=coverage_status,
            suspect_match=suspect_match,
            chapter_numbers=cleaned_chapters,
            missing_chapters=missing_chapters,
            notes="; ".join(dict.fromkeys(note_parts)),
        )

    def scan(self, entry: MangaInput) -> ChapterScanResult:
        try:
            candidates = self._scored_candidates(entry)
            if not candidates:
                return self._build_result(entry, None)
            best = candidates[0]
            if best.confidence < self.minimum_match_confidence:
                return self._build_result(
                    entry,
                    None,
                    notes=(
                        f"best candidate below confidence floor "
                        f"({best.confidence:.2f} < {self.minimum_match_confidence:.2f}): {best.matched_title}",
                    ),
                )
            chapters = self.get_chapter_numbers(best, entry)
            return self._build_result(entry, best, chapters)
        except Exception as exc:
            return ChapterScanResult(
                input_title=entry.title,
                input_author=entry.author,
                input_artist=entry.artist,
                site=self.name,
                confidence_label="suspect_match",
                coverage_status="error",
                suspect_match=True,
                notes=f"scan error: {exc}",
            )

    @abstractmethod
    def search(self, query: str, entry: MangaInput) -> list[SeriesMatch]:
        raise NotImplementedError

    def get_chapter_numbers(self, match: SeriesMatch, entry: MangaInput) -> list[float]:
        if not match.url:
            return []
        html = self._request(match.url)
        return self._extract_chapter_numbers_from_html(html)
