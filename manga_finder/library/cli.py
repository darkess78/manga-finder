import json
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path, PureWindowsPath

from ..matching import exact_title_key
from . import archive_metadata, catalogs, discovery, fmd2_probe, fmd2_queue, inventory, planner, probe_selection, quality, status
from .archive_matching import GUID, read_db


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def add_parser(subparsers):
    library = subparsers.add_parser("library", help="Plan an archive-aware FMD2 library")
    actions = library.add_subparsers(dest="library_command", required=True)

    backup = actions.add_parser("backup", help="Index a TachiyomiSY or Mihon .tachibk file")
    backup.add_argument("input", type=Path)
    backup.add_argument("output", type=Path)
    archives = actions.add_parser("archives", help="Index an archive directory with read-only access")
    archives.add_argument("input", type=Path)
    archives.add_argument("output", type=Path)
    archives.add_argument("--previous", type=Path, help="Recheck paths omitted from a previous scan")
    archive_chapters = actions.add_parser("archive-chapters", help="Read chapter numbers from ambiguous archives' ComicInfo")
    archive_chapters.add_argument("index", type=Path)
    archive_chapters.add_argument("archive_root", type=Path)

    fetch = actions.add_parser("catalog", help="Fetch public chapter listings")
    fetch.add_argument("source", choices=("asura", "mangadex"))
    fetch.add_argument("output", type=Path)
    fetch.add_argument("--previous", type=Path, help="Reuse unchanged Asura chapter lists from a recent snapshot")
    dex_input = fetch.add_mutually_exclusive_group()
    dex_input.add_argument("--ids", type=Path, help="MangaDex title IDs, one per line")
    dex_input.add_argument("--backup-index", type=Path, help="Use MangaDex favorites from the backup index")
    labels = actions.add_parser("status", help="Record source status labels without treating them as verified")
    labels.add_argument("ids", type=Path)
    labels.add_argument("output", type=Path)
    publisher = actions.add_parser("manga-up-status", help="Check linked Manga UP! catalogs for publication and access")
    publisher.add_argument("coverage", type=Path)
    publisher.add_argument("output", type=Path)

    candidates = actions.add_parser("discover", help="Find alternate URLs from FMD2 catalogs")
    candidates.add_argument("backup_index", type=Path)
    candidates.add_argument("output", type=Path)
    candidates.add_argument("--fmd2", type=Path, required=True)
    candidates.add_argument("--cache", type=Path, required=True)
    candidates.add_argument("--extractor", type=Path, help="7-Zip executable to fetch missing FMD2 catalogs")

    xcomic_search = actions.add_parser("discover-xcomic", help="Find English XComic editions for held or failed chapters")
    xcomic_search.add_argument("progress", type=Path)
    xcomic_search.add_argument("output", type=Path)
    xcomic_search.add_argument("--limit", type=int, default=30, help="Maximum titles to search")
    xcomic_search.add_argument("--per-title", type=int, default=4, help="Maximum editions to probe per title")
    xcomic_search.add_argument("--exclude", type=Path, action="append", default=[])
    xcomic_search.add_argument("--coverage", type=Path, help="Also search titles with gaps in source-coverage.json")

    select = actions.add_parser("select-probes", help="Choose additional exact-title FMD2 checks")
    select.add_argument("catalog_matches", type=Path)
    select.add_argument("coverage", type=Path)
    select.add_argument("output", type=Path)
    select.add_argument("--per-site", type=int, default=20)
    select.add_argument("--per-title", type=int, default=3)
    select.add_argument("--exclude", type=Path, action="append", default=[])

    public = actions.add_parser("check-public-catalogs", help="Read exact public chapter lists without starting FMD2")
    public.add_argument("cases", type=Path)
    public.add_argument("output", type=Path)

    probe = actions.add_parser("prepare-probes", help="Prepare an isolated FMD2 profile for read-only checks")
    probe.add_argument("cases", type=Path)
    probe.add_argument("profile", type=Path)
    probe.add_argument("--fmd2", type=Path, required=True)
    collect = actions.add_parser("capture-probes", help="Collect result files from the isolated FMD2 profile")
    collect.add_argument("profile", type=Path)
    collect.add_argument("output", type=Path)

    sample = actions.add_parser("quality", help="Compare public image samples for matching chapters")
    sample.add_argument("cases", type=Path)
    sample.add_argument("output", type=Path)

    audit = actions.add_parser("audit-archive-pages", help="Compare ordered CBZ images with known source page hashes")
    audit.add_argument("cases", type=Path)
    audit.add_argument("archive_root", type=Path)
    audit.add_argument("output", type=Path)

    plan = actions.add_parser("plan", help="Compare coverage and generate a deduped paused queue")
    plan.add_argument("--backup-index", type=Path, required=True)
    plan.add_argument("--archive-index", type=Path, required=True)
    plan.add_argument("--fmd2-snapshot", type=Path, required=True)
    plan.add_argument("--evidence", type=Path, required=True)
    plan.add_argument("--output", type=Path, required=True)
    plan.add_argument("--historical-root", type=PureWindowsPath, action="append", default=[])
    plan.add_argument("--other-archive-root", type=Path)
    plan.add_argument("--source-holds", type=Path,
                      help="JSON mapping of unavailable FMD2 module IDs to their hold reasons")
    plan.add_argument("--recheck-dormant", action="store_true",
                      help="Recheck stopped or failed FMD2 chapters against archives and live sources")

    queue = actions.add_parser("queue", help="Verify or apply a plan to closed FMD2 databases")
    queue.add_argument("plan", type=Path)
    queue.add_argument("--userdata", type=Path, required=True)
    queue.add_argument("--download-root", type=Path, required=True)
    queue.add_argument("--backup-dir", type=Path, required=True)
    queue.add_argument("--apply", action="store_true", help="Update the closed app after saving its databases")


def discovery_input(backup_db, target):
    groups = defaultdict(lambda: {"titles": set(), "authors": set()})
    with read_db(backup_db) as db:
        for title, custom, author in db.execute(
            "SELECT title,custom_title,author FROM series WHERE favorite=1"
        ):
            for name in (title, custom):
                key = exact_title_key(name)
                if key:
                    groups[key]["titles"].add(name)
                    if author:
                        groups[key]["authors"].add(author)
    data = {key: {name: sorted(values) for name, values in record.items()}
            for key, record in groups.items()}
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def manga_ids(backup_db):
    with read_db(backup_db) as db:
        ids = [
            match.group(0).lower()
            for url, in db.execute("SELECT url FROM series WHERE favorite=1 AND source='MangaDex'")
            if (match := GUID.search(url))
        ]
    return list(dict.fromkeys(ids))


def run(args):
    action = args.library_command
    if action == "backup":
        print(json.dumps(inventory.catalog_backup(args.input, args.output), ensure_ascii=True))
    elif action == "archives":
        result = inventory.catalog_archives(args.input, args.output, args.previous)
        print(json.dumps(result, ensure_ascii=True))
        if result["read_errors"]:
            raise ValueError("Archive scan was incomplete. Rerun before using this inventory.")
    elif action == "archive-chapters":
        if not args.index.is_file() or not args.archive_root.is_dir():
            raise ValueError("The archive index and read-only archive root must exist")
        print(json.dumps(archive_metadata.resolve_archive_chapters(args.index, args.archive_root)))
    elif action == "catalog":
        if args.source == "asura":
            catalogs.fetch_asura(args.output, args.previous)
        elif args.previous is not None:
            raise ValueError("--previous is only available for the Asura catalog")
        elif args.ids:
            catalogs.fetch_mangadex(args.output, args.ids.read_text(encoding="utf-8-sig").split())
        elif args.backup_index:
            catalogs.fetch_mangadex(args.output, manga_ids(args.backup_index))
        else:
            raise ValueError("MangaDex requires --ids or --backup-index")
    elif action == "status":
        status.fetch_status_evidence(args.ids, args.output)
    elif action == "manga-up-status":
        status.fetch_manga_up_evidence(read_json(args.coverage), args.output)
    elif action == "discover":
        args.cache.mkdir(parents=True, exist_ok=True)
        wanted = args.cache / "wanted-titles.json"
        discovery_input(args.backup_index, wanted)
        discovery.discover(wanted, args.output, args.fmd2, args.cache, args.extractor)
    elif action == "discover-xcomic":
        from . import xcomic

        previous = [case for path in args.exclude for case in read_json(path)]
        coverage = read_json(args.coverage) if args.coverage else ()
        xcomic.discover(read_json(args.progress), args.output, args.limit, args.per_title, previous, coverage)
    elif action == "select-probes":
        matches = read_json(args.catalog_matches)["matches"]
        coverage = read_json(args.coverage)
        if coverage and "source" not in coverage[0]:
            for row in coverage:
                row["source"] = next((site["site"] for site in row["observed_coverage"]), "")
        previous = [row for path in args.exclude for row in read_json(path)]
        priorities = {
            exact_title_key(row["title"]): sum(row["counts"].get(reason, 0) for reason in ("no_live_source", "source_held"))
            for row in coverage
        }
        cases = probe_selection.select(matches, coverage, args.per_site, args.per_title, previous, priorities)
        args.output.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    elif action == "check-public-catalogs":
        from .public_catalogs import check_catalogs

        count = check_catalogs(read_json(args.cases), args.output)
        print(f"Checked {count} source catalog candidates.")
    elif action == "prepare-probes":
        fmd2_probe.stage(args.cases, args.fmd2, args.profile)
    elif action == "capture-probes":
        fmd2_probe.export(args.profile, args.output)
    elif action == "quality":
        quality.compare_samples(read_json(args.cases), args.output)
    elif action == "audit-archive-pages":
        from .archive_quality import audit

        count = audit(read_json(args.cases), args.archive_root, args.output)
        print(f"Checked {count} chapter archives against source page hashes.")
    elif action == "plan":
        result = planner.plan_library(
            args.backup_index, args.archive_index, args.fmd2_snapshot, args.evidence,
            args.output, args.historical_root, args.other_archive_root,
            include_dormant=not args.recheck_dormant,
            source_holds=read_json(args.source_holds) if args.source_holds else None,
        )
        print(json.dumps(result, ensure_ascii=True, indent=2))
    elif action == "queue":
        if args.apply:
            if not args.userdata.is_dir():
                raise ValueError("FMD2 userdata directory is missing")
            result = subprocess.run(
                ["tasklist.exe", "/FI", "IMAGENAME eq fmd.exe", "/NH", "/FO", "CSV"],
                check=True, capture_output=True, text=True,
            )
            if '"fmd.exe"' in result.stdout.casefold():
                raise ValueError("Close FMD2 before applying the queue")
        backup = args.backup_dir / datetime.now().strftime("dedupe-queue-%Y%m%d-%H%M%S")
        fmd2_queue.apply(read_json(args.plan), args.userdata, backup,
                         args.download_root, dry_run=not args.apply)
