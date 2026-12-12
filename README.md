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
- Adapters for MangaDex, WeebDex, AsuraScans, LHTranslation, GDScans, RizzFables, Webtoons, FlameComics, HariManga, MangaHere, and MangaBuddy

## Archive-aware library planning

`manga-finder library` can index a TachiyomiSY or Mihon backup and a read-only archive
directory, compare public chapter lists, and prepare a paused Free Manga Downloader 2
queue. It selects sources for individual chapters, so an earlier run and a later
continuation can come from different sites. Existing archives, likely archive matches,
and unverified chapters stay out of the new queue.

```text
python -m manga_finder library backup library.tachibk evidence/library.sqlite
python -m manga_finder library archives /media/manga evidence/archives.sqlite
python -m manga_finder library catalog asura evidence/asura-live.json
python -m manga_finder library catalog mangadex evidence/mangadex-live.json --backup-index evidence/library.sqlite
python -m manga_finder library status manga-ids.txt evidence/site-status-evidence.json
python -m manga_finder library plan --backup-index evidence/library.sqlite --archive-index evidence/archives.sqlite --fmd2-snapshot evidence/fmd2-snapshot --evidence evidence --output output
```

For a faster Asura refresh, add `--previous evidence/asura-live.json`. The
previous snapshot can also be the output path. Asura chapter lists can be
reused for up to 12 hours when the catalog still reports the same chapter
count, update timestamps, and recent chapter details. Omit `--previous` for
a fresh chapter-list request for every title.

The FMD2 snapshot contains read-only copies of `favorites.db`, `downloads.db`, and,
optionally, a `streampc-files.json` array of relative archive paths. Supply
`--historical-root` for every old FMD2 download root used by the archive inventory
and `--other-archive-root` to check a secondary local library. Use
`--recheck-dormant` to reassess stopped or failed chapters. The queue command
preserves the original rows in its backup and moves eligible chapters into
the new paused queue.

Pass `--source-holds source-holds.json` to use the queue manager's current
source holds. The file maps FMD2 module IDs to objects with a `reason` field.
Plans keep those sources' catalog observations and exclude their download
routes while the hold is in effect.

`discover` provides title matches from FMD2's local or published catalogs.
`discover-xcomic` reads `needs_followup` from a download audit and creates a
probe list for English editions of the titles with the most held or failed chapters.
Pass `--coverage source-coverage.json` to include titles with missing chapter sources.
When catalog rows provide counts and chapter numbers, discovery prioritizes broad
coverage and recent chapters for native verification.
Pass that list to `prepare-probes` and retain the captured observations for `plan`.
`manga-finder library check-public-catalogs cases.json public-catalogs.json` reads chapter routes from MangaDex, MangaHere, MangaK, MangaPill, Weeb Central, and ZazaManga. The output records the displayed chapter numbers and reader URLs for media verification.

`manga-finder library audit-archive-pages cases.json D:/Manga archive-audit.json`
checks a CBZ against known source images. Each case provides an `archive` path
relative to the archive root, a `source` reader URL, and an ordered `page_sha256`
list from that reader. The report identifies changed page positions and count
differences. This checks encoded bytes, so a re-encoded copy can produce a difference.
`select-probes`, `prepare-probes`, and `capture-probes` allow a separate FMD2
profile to verify which chapters those adapters can list. `source-coverage.json`
records the furthest observed chapter, the actual ranges, chapter gaps, direct links
where available, and alternate sites whose listings still need checking. Saved reader
URLs for gaps retain their original spelling and require verification before queuing.
Site labels like completed or hiatus are reported independently of chapter coverage.
When creator credits vary, a verified alias can match an exact Asura catalog page
using an independent title reference.
Verified chapter numbers can map WEBTOON reader IDs to printed story numbers,
keeping separately listed afterwords in the right order.
The optional `quality` command compares public image samples and requires the
`quality` extra. To check URLs from a chapter catalog, pass a JSON array with a
`readers` object for each chapter. The keys can be `MangaK`, `MangaPill`,
`Weeb Central`, or `ZazaManga`.

```json
[
  {
    "title": "Ichi the Witch",
    "number": 109,
    "readers": {
      "MangaPill": "https://mangapill.com/chapters/8278-10109000/madan-no-ichi-chapter-109"
    }
  }
]
```

Run `manga-finder library quality reader-cases.json reader-quality.json` to
record the reader's page count and the sampled pages' dimensions and SHA-256
hashes. A two-source comparison reports a higher-resolution choice when the
sampled artwork matches and the width difference is at least 15 percent.

`library queue` verifies an update on database copies by default. To apply it,
close FMD2, point `--userdata` at its data directory, and pass `--apply`.
The command backs up the databases before replacing them. The imported tasks
start in the Stopped state.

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
- `best_match_*`
- `best_coverage_*`
- `best_trusted_*`
- `notes`

Common `coverage_status` values include `dense_coverage`, `moderate_coverage`, `partial_coverage`, `fragmented_archive`, `sparse_coverage`, `split_chapter_coverage`, `no_chapters`, and `no_match`.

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
  --output "/path/to/manga_site_scan.csv" \
  --workers 4
```

Installed entrypoint:

```bash
manga-finder scan \
  --input "/path/to/mihon_library.csv" \
  --output "/path/to/manga_site_scan.csv"
```

Create a one-row-per-title subset from a full scan CSV:

```bash
manga-finder subset \
  --input "/path/to/manga_site_scan_full.csv" \
  --output "/path/to/manga_site_scan_best.csv" \
  --strategy trusted
```

Keep only full-coverage rows from that subset:

```bash
manga-finder subset \
  --input "/path/to/manga_site_scan_full.csv" \
  --output "/path/to/manga_site_scan_best_full_only.csv" \
  --strategy trusted \
  --only-full-coverage \
  --require-trusted
```

Export links from a scan or subset CSV into a newline-delimited text file:

```bash
manga-finder links \
  --input "/path/to/manga_site_scan_best.csv" \
  --output "/path/to/manga_links.txt"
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

Useful scan options:

- `--delay 0.25` sets a per-site request delay in seconds
- `--workers 4` scans multiple sites in parallel for each title while preserving grouped CSV output
- `subset --strategy trusted|coverage|match` reduces a full scan CSV to one selected row per title
- `subset --only-full-coverage --require-trusted` drops partial/suspect rows and keeps only dense or moderate coverage
- `links --column matched_url [--dedupe]` exports one CSV column into a `.txt` file with one value per line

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
  --site AsuraScans \
  --site Webtoons \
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
- Some WordPress/Madara-style sites expose series pages but not a public numeric chapter list. Those adapters can still return a valid title match with `no_chapters`.
- Coverage heuristics are intentionally conservative. The tool prefers suppressing questionable missing-chapter claims over overconfident output.
- Some older notes in this repo describe adapter behavior discovered during manual probing; the code is the source of truth.

## Before Publishing To GitHub

Still worth deciding before the first public push:

- choose a license
- decide whether any local CSV exports or benchmark data should stay private
- add CI once you are ready to install dependencies in the runner
