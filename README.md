# manga-finder

Small Python CLI for scanning manga sites from a Mihon-export-style CSV and reporting title match quality plus chapter coverage.

## Status

This is still an MVP. The codebase is now structured enough to publish, test, and iterate on, but the live site adapters are still scraper-based and can drift when upstream HTML or endpoints change.

Current stable pieces:

- Mihon-style CSV input with rows shaped like `title,author,artist`
- Site adapter architecture
- Alias/transliteration-aware title matching for common title variants
- Chapter coverage and gap heuristics
- Confidence and coverage labeling
- Streaming CSV output with checkpoint/resume support
- Adapters for MangaDex, WeebDex, MangaHere, and MangaBuddy

## Output

The main `scan` command writes one CSV row per input title per site with:

- `input_title`
- `input_author`
- `input_artist`
- `site`
- `match_confidence`
- `confidence_label`
- `coverage_status`
- `suspect_match`
- `matched_title`
- `matched_url`
- `chapter_count`
- `min_chapter`
- `max_chapter`
- `missing_chapters`
- `notes`

## Installation

This project was originally developed on Ubuntu. It also works fine from WSL or Linux, but path examples in older notes may still show Ubuntu-style home directories.

Create a virtual environment and install the package in editable mode:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

The live HTML-based adapters require the declared dependencies in `pyproject.toml`. If `bs4` or `lxml` are missing, the CLI will import correctly but live scans against HTML-backed sites will fail.

## Usage

Basic scan:

```bash
python3 -m manga_finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan.csv"
```

Installed entrypoint:

```bash
manga-finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan.csv"
```

Resumable full-library run:

```bash
manga-finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan_full.csv" \
  --delay 0.25 \
  --flush-every 10 \
  --checkpoint-file "/path/to/manga_site_scan_full.checkpoint.json"
```

Resume the same run later:

```bash
manga-finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan_full.csv" \
  --delay 0.25 \
  --flush-every 10 \
  --checkpoint-file "/path/to/manga_site_scan_full.checkpoint.json" \
  --resume
```

Chunk a large library into deterministic slices:

```bash
manga-finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan_chunk_000.csv" \
  --offset 0 \
  --chunk-size 250
```

Limit scanning to selected sites:

```bash
manga-finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan_mangadex_only.csv" \
  --site MangaDex \
  --site MangaBuddy
```

## Tests

The test suite covers the stable, deterministic logic only. It does not hit live sites.

Run it with:

```bash
python3 -m unittest discover -s tests -v
```

## Benchmarks

Curated title-matching and adapter spot checks:

```bash
python3 benchmark_titles.py --delay 0.0
```

Real-library sample benchmark:

```bash
python3 benchmark_library.py \
  --input "/path/to/mihon_library.csv" \
  --site WeebDex \
  --limit 25 \
  --offset 0 \
  --delay 0.0
```

## Project Layout

- `manga_finder/main.py`: CLI entrypoint and resumable scan handling
- `manga_finder/search.py`: per-title scan orchestration
- `manga_finder/matching.py`: alias-aware title matching and false-positive penalties
- `manga_finder/chapters.py`: coverage analysis and missing-chapter inference
- `manga_finder/sites/`: per-site adapters
- `benchmark_titles.py`: curated spot checks
- `benchmark_library.py`: sample real-library benchmark
- `list_all_chapters.py`: utility script for exporting best-match chapter lists

## Known Limitations

- Live adapters depend on third-party site structure and may break when markup or hidden endpoints change.
- There is no anti-bot or browser automation layer here. Sites that require JS execution or strict bot mitigation will remain unreliable.
- Coverage heuristics are intentionally conservative. The tool prefers suppressing questionable missing-chapter claims over overconfident output.
- Some older notes in this repo describe adapter behavior discovered during manual probing; the code is the source of truth.

## Before Publishing To GitHub

Still worth deciding before the first public push:

- choose a license
- decide whether any local CSV exports or benchmark data should stay private
- add CI once you are ready to install dependencies in the runner
