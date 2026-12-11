from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from manga_finder.input import read_mihon_csv
from manga_finder.search import scan_titles


INTERESTING_COVERAGE = {
    "partial_coverage",
    "fragmented_archive",
    "sparse_coverage",
    "split_chapter_coverage",
    "no_chapters",
    "no_match",
    "suspect_match",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a real Mihon-library benchmark sample")
    parser.add_argument("--input", required=True, type=Path, help="Input Mihon CSV path")
    parser.add_argument("--site", action="append", default=[], help="Limit to specific site(s)")
    parser.add_argument("--limit", type=int, default=25, help="Limit number of library rows")
    parser.add_argument("--offset", type=int, default=0, help="Skip this many library rows first")
    parser.add_argument("--delay", type=float, default=0.0, help="Per-request delay in seconds")
    parser.add_argument("--show", type=int, default=20, help="How many interesting rows to print")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    entries = read_mihon_csv(args.input)
    if args.offset:
        entries = entries[args.offset :]
    if args.limit is not None:
        entries = entries[: args.limit]

    results = scan_titles(entries, site_names=args.site or None, delay_seconds=args.delay)
    confidence_counts = Counter(result.confidence_label for result in results)
    coverage_counts = Counter(result.coverage_status for result in results)

    print(f"Scanned {len(results)} result rows from {len(entries)} library entries")
    print("Confidence:")
    for label, count in sorted(confidence_counts.items()):
        print(f"  {label}: {count}")
    print("Coverage:")
    for label, count in sorted(coverage_counts.items()):
        print(f"  {label}: {count}")

    interesting = [
        result
        for result in results
        if result.confidence_label in {"low_confidence", "suspect_match"}
        or result.coverage_status in INTERESTING_COVERAGE
    ]

    if interesting:
        print("\nInteresting rows:")
        for result in interesting[: args.show]:
            print(
                f"- {result.site}: {result.input_title}\n"
                f"    matched={result.matched_title!r} conf={result.match_confidence} "
                f"label={result.confidence_label} coverage={result.coverage_status}\n"
                f"    notes={result.notes}"
            )
    else:
        print("\nNo interesting rows in this slice.")


if __name__ == "__main__":
    main()
