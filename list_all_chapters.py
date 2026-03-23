#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
list_all_chapters.py

Usage:
    python list_all_chapters.py --input <csv> --output <csv>

The script:
* Reads a CSV/TSV that contains a single column of titles (no header is required).
* Scans each title against all manga‑finder adapters.
* Writes a CSV that contains all normal scan columns plus
  a `chapter_numbers` column (comma‑separated list of every numeric label).
"""

import argparse
import csv
import pathlib
from typing import List

from manga_finder.models import ChapterScanResult, MangaInput
from manga_finder.sites import get_site_adapters

# -------------------------------

def read_titles(path: pathlib.Path) -> List[MangaInput]:
    """Read a CSV/TSV that contains a single column of titles."""
    titles: List[MangaInput] = []
    with path.open(encoding="utf-8") as fp:
        reader = csv.reader(fp)
        for row in reader:
            if not row:
                continue
            titles.append(MangaInput(title=row[0].strip()))
    return titles


def scan_all(titles: List[MangaInput]) -> List[ChapterScanResult]:
    adapters = get_site_adapters(None, delay_seconds=0.5)
    results: List[ChapterScanResult] = []
    for entry in titles:
        best: ChapterScanResult | None = None
        for adapter in adapters:
            res = adapter.scan(entry)
            if best is None or res.match_confidence > best.match_confidence:
                best = res
        if best:
            results.append(best)
    return results


def write_results(path: pathlib.Path, results: List[ChapterScanResult]):
    fieldnames = [
        "input_title",
        "input_author",
        "input_artist",
        "site",
        "match_confidence",
        "confidence_label",
        "coverage_status",
        "suspect_match",
        "matched_title",
        "matched_url",
        "chapter_count",
        "min_chapter",
        "max_chapter",
        "missing_chapters",
        "notes",
        "chapter_numbers",
    ]
    with path.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow(
                {
                    "input_title": r.input_title,
                    "input_author": r.input_author,
                    "input_artist": r.input_artist,
                    "site": r.site,
                    "match_confidence": r.match_confidence,
                    "confidence_label": r.confidence_label,
                    "coverage_status": r.coverage_status,
                    "suspect_match": str(r.suspect_match).lower(),
                    "matched_title": r.matched_title,
                    "matched_url": r.matched_url,
                    "chapter_count": r.chapter_count,
                    "min_chapter": r.min_chapter if r.min_chapter is not None else "",
                    "max_chapter": r.max_chapter if r.max_chapter is not None else "",
                    "missing_chapters": ",".join(map(str, r.missing_chapters)),
                    "notes": r.notes,
                    "chapter_numbers": ",".join(map(str, r.chapter_numbers)),
                }
            )

# -------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a CSV with a full chapter list for each manga."
    )
    parser.add_argument("--input", required=True, help="Path to CSV/TSV with a column of titles")
    parser.add_argument("--output", required=True, help="Where to write the results")
    parser.add_argument("--limit", type=int, default=None, help="Process only the first N titles (for quick tests)")
    args = parser.parse_args()

    titles = read_titles(pathlib.Path(args.input))
    if not titles:
        print("No titles found in the input file.")
        return

    results = scan_all(titles)
    write_results(pathlib.Path(args.output), results)
    print(f"Done – {len(results)} entries written to {args.output}")


if __name__ == "__main__":
    main()
