from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .input import read_mihon_csv
from .library.cli import add_parser as add_library_parser, run as run_library
from .links import write_links_txt
from .models import MangaInput
from .output import ResultCsvWriter, write_results_csv
from .search import scan_titles, scan_titles_iter
from .subset import FULL_COVERAGE_STATUSES, write_subset_csv


@dataclass(slots=True)
class ScanCheckpoint:
    next_input_offset: int = 0
    completed_input_rows: int = 0
    written_result_rows: int = 0
    sites_per_entry: int = 0
    last_completed_title: str = ""


def load_checkpoint(path: Path) -> ScanCheckpoint:
    if not path.exists():
        return ScanCheckpoint()
    data = json.loads(path.read_text(encoding="utf-8"))
    return ScanCheckpoint(
        next_input_offset=int(data.get("next_input_offset", 0)),
        completed_input_rows=int(data.get("completed_input_rows", 0)),
        written_result_rows=int(data.get("written_result_rows", 0)),
        sites_per_entry=int(data.get("sites_per_entry", 0)),
        last_completed_title=str(data.get("last_completed_title", "")),
    )


def save_checkpoint(path: Path, checkpoint: ScanCheckpoint) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(checkpoint), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="manga-finder")
    sub = parser.add_subparsers(dest="command", required=True)

    scan_parser = sub.add_parser("scan", help="Scan manga sites from a Mihon CSV")
    scan_parser.add_argument("--input", required=True, type=Path, help="Input Mihon CSV path")
    scan_parser.add_argument("--output", required=True, type=Path, help="Output CSV path")
    scan_parser.add_argument("--site", action="append", default=[], help="Limit to specific site(s)")
    scan_parser.add_argument("--limit", type=int, default=None, help="Limit number of input rows")
    scan_parser.add_argument("--offset", type=int, default=0, help="Skip this many input rows before scanning")
    scan_parser.add_argument("--chunk-size", type=int, default=None, help="Only scan this many rows from the starting offset")
    scan_parser.add_argument("--delay", type=float, default=0.5, help="Delay between requests per site in seconds")
    scan_parser.add_argument("--workers", type=int, default=1, help="Parallel site scans per title")
    scan_parser.add_argument("--flush-every", type=int, default=1, help="Flush output every N input rows")
    scan_parser.add_argument("--checkpoint-file", type=Path, default=None, help="JSON checkpoint path for resumable scans")
    scan_parser.add_argument("--resume", action="store_true", help="Resume from the checkpoint file and append to output")

    subset_parser = sub.add_parser("subset", help="Reduce a full scan CSV to one selected row per title")
    subset_parser.add_argument("--input", required=True, type=Path, help="Input scan CSV path")
    subset_parser.add_argument("--output", required=True, type=Path, help="Output subset CSV path")
    subset_parser.add_argument(
        "--strategy",
        choices=["trusted", "coverage", "match"],
        default="trusted",
        help="How to define the one kept row per title",
    )
    subset_parser.add_argument(
        "--keep-coverage-status",
        action="append",
        default=[],
        help="Only keep selected rows with these coverage status values",
    )
    subset_parser.add_argument(
        "--only-full-coverage",
        action="store_true",
        help="Only keep dense_coverage and moderate_coverage rows",
    )
    subset_parser.add_argument(
        "--require-trusted",
        action="store_true",
        help="Drop rows whose selected result is suspect or unmatched",
    )

    links_parser = sub.add_parser("links", help="Export one link per line from a scan or subset CSV")
    links_parser.add_argument("--input", required=True, type=Path, help="Input scan/subset CSV path")
    links_parser.add_argument("--output", required=True, type=Path, help="Output text file path")
    links_parser.add_argument("--column", default="matched_url", help="CSV column to export from")
    links_parser.add_argument("--dedupe", action="store_true", help="Drop duplicate links while preserving first-seen order")
    add_library_parser(sub)
    return parser


def _slice_entries(entries: list[MangaInput], offset: int, limit: int | None, chunk_size: int | None) -> list[MangaInput]:
    selected = entries[offset:]
    if chunk_size is not None:
        selected = selected[:chunk_size]
    if limit is not None:
        selected = selected[:limit]
    return selected


def run_streaming_scan(args: argparse.Namespace) -> None:
    entries = read_mihon_csv(args.input)
    checkpoint = ScanCheckpoint()
    start_offset = args.offset
    append_output = False

    if args.resume:
        if args.checkpoint_file is None:
            raise SystemExit("--resume requires --checkpoint-file")
        checkpoint = load_checkpoint(args.checkpoint_file)
        start_offset = max(start_offset, checkpoint.next_input_offset)
        append_output = True
        print(
            f"Resuming from input row offset {start_offset} "
            f"after {checkpoint.completed_input_rows} completed row(s)"
        )

    selected_entries = _slice_entries(entries, start_offset, args.limit, args.chunk_size)
    total_rows = len(selected_entries)
    if total_rows == 0:
        print("No input rows selected for scanning.")
        return

    sites_per_entry = len(args.site) if args.site else max(checkpoint.sites_per_entry, 4)
    completed_rows = 0
    written_rows = 0
    cumulative_completed_rows = checkpoint.completed_input_rows if args.resume else 0
    cumulative_written_rows = checkpoint.written_result_rows if args.resume else 0

    with ResultCsvWriter(args.output, append=append_output) as writer:
        for completed_rows, entry, entry_results in scan_titles_iter(
            selected_entries,
            site_names=args.site or None,
            delay_seconds=args.delay,
            site_workers=args.workers,
        ):
            for result in entry_results:
                writer.write_result(result, flush=False)
                written_rows += 1
                cumulative_written_rows += 1

            cumulative_completed_rows += 1
            should_flush = args.flush_every <= 1 or (completed_rows % args.flush_every == 0) or (completed_rows == total_rows)
            if should_flush:
                writer.flush()

            if args.checkpoint_file is not None:
                save_checkpoint(
                    args.checkpoint_file,
                    ScanCheckpoint(
                        next_input_offset=start_offset + completed_rows,
                        completed_input_rows=cumulative_completed_rows,
                        written_result_rows=cumulative_written_rows,
                        sites_per_entry=max(sites_per_entry, len(entry_results)),
                        last_completed_title=entry.title,
                    ),
                )

    print(f"Wrote {written_rows} result rows from {completed_rows} input rows to {args.output}")
    if args.checkpoint_file is not None:
        print(f"Checkpoint saved to {args.checkpoint_file}")


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.command == "scan":
            if args.workers < 1:
                raise SystemExit("--workers must be >= 1")
            if args.checkpoint_file is not None or args.offset or args.chunk_size is not None or args.resume or args.flush_every != 1:
                run_streaming_scan(args)
                return

            entries = read_mihon_csv(args.input)
            if args.limit is not None:
                entries = entries[: args.limit]
            results = scan_titles(
                entries,
                site_names=args.site or None,
                delay_seconds=args.delay,
                site_workers=args.workers,
            )
            write_results_csv(args.output, results)
            print(f"Wrote {len(results)} rows to {args.output}")
        elif args.command == "subset":
            keep_coverage_statuses = set(args.keep_coverage_status)
            if args.only_full_coverage:
                keep_coverage_statuses.update(FULL_COVERAGE_STATUSES)
            written = write_subset_csv(
                args.input,
                args.output,
                args.strategy,
                keep_coverage_statuses=keep_coverage_statuses or None,
                require_trusted=args.require_trusted,
            )
            print(f"Wrote {written} subset rows to {args.output}")
        elif args.command == "links":
            written = write_links_txt(args.input, args.output, column=args.column, dedupe=args.dedupe)
            print(f"Wrote {written} links to {args.output}")
        elif args.command == "library":
            run_library(args)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
