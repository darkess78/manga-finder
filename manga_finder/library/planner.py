import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PureWindowsPath
from urllib.parse import parse_qs, urlsplit

from ..chapters import analyze_chapter_coverage
from ..matching import author_key, verified_title_keys
from . import archive_matching as inventory


ASURA = inventory.MODULES["Asura Scans"]
DEX = inventory.MANGADEX
WEBTOON = inventory.MODULES["Webtoons.com"]
WEEB_CENTRAL = "abbde9b6468f45939e5603416d73ac47"
XCOMIC = inventory.MODULES["XComic"]
FMD2_STATUS = {"0": "completed", "1": "ongoing", "2": "hiatus", "3": "cancelled"}
PREFERENCE = {
    "WEBTOON": 0, "Asura Scans": 1, "MangaDex": 2, "FlameComics": 3,
    "LHTranslation": 3, "GDScans": 3, "Weeb Central": 4, "MangaFire": 5,
    "MangaDotNet": 6, "MangaHere": 7, "FanFox": 8, "MangaKatana": 9,
    "MangaK": 10, "MangaNato": 11, "MangaKakalot": 12, "MangaGo": 13, "MangaHub": 14, "XComic": 15,
}
EPISODE = re.compile(
    r"(?:^|[^a-z])(?:episode|ep|chapter|ch)[ ._#-]*(\d+(?:[.,]\d+)?)(?![a-z0-9]|[.,]\d)", re.I
)
SEASON_CHAPTER = re.compile(
    r"^\s*\(?\s*(?:season\s*|s)(\d+)[\s.):_-]+"
    r"(?:episode|ep|chapter|ch)[ ._#:-]*(\d+(?:[.,]\d+)?)(?![a-z0-9]|[.,]\d)", re.I
)
WEEB_CHAPTER_ALIAS = re.compile(r"^(?:#|Hunt)\s+(\d+(?:\.\d+)?)(?:\s+Last Read\s+\S+)?$", re.I)


def season_chapter(label):
    match = SEASON_CHAPTER.match(label or "")
    return (int(match[1]), inventory.chapter_key(match[2])) if match else None


def observed_number(module, chapter_link, chapter_title):
    if module == WEBTOON:
        params = parse_qs(urlsplit(chapter_link or "").query)
        if params.get("episode_no"):
            return inventory.chapter_key(params["episode_no"][0])
    if season_chapter(chapter_title):
        # A season can restart at chapter 1. The verified route mapping takes precedence.
        return None
    if module == WEEB_CENTRAL and (alias := WEEB_CHAPTER_ALIAS.fullmatch(chapter_title or "")):
        return inventory.chapter_key(alias[1])
    matches = {inventory.chapter_key(match[1]) for match in EPISODE.finditer(chapter_title or "")}
    if len(matches) == 1:
        return next(iter(matches))
    return inventory.chapter_key(chapter_title)


def backup_chapter_number(module, link, name, value):
    numeric = inventory.number_key(value)
    label = observed_number(module, link, name)
    if label and (numeric is None or Decimal(label) == Decimal(numeric)):
        return label
    return numeric


def saved_reader_link(link):
    if not link or any(character.isspace() for character in link):
        return None
    try:
        url = urlsplit(link)
    except ValueError:
        return None
    if url.scheme == "https" and url.hostname and url.username is None and url.password is None and url.path:
        return link
    return None


@dataclass(frozen=True)
class Edition:
    site: str
    module: str
    link: str
    url: str


@dataclass(frozen=True)
class ChapterEquivalence:
    duplicate: str
    canonical: tuple[str, ...]
    edition: Edition
    comparison: str


@dataclass
class Series:
    title: str
    aliases: set = field(default_factory=set)
    authors: set = field(default_factory=set)
    expected: set = field(default_factory=set)
    backup_ids: set = field(default_factory=set)
    sources: defaultdict = field(default_factory=lambda: defaultdict(dict))
    statuses: dict = field(default_factory=dict)
    direct_links: defaultdict = field(default_factory=lambda: defaultdict(set))
    saved_reader_links: defaultdict = field(default_factory=lambda: defaultdict(set))
    alias_evidence: list = field(default_factory=list)
    image_samples: dict = field(default_factory=dict)
    chapter_equivalences: list[ChapterEquivalence] = field(default_factory=list)
    archived_routes: list[dict] = field(default_factory=list)
    edition_reviews: dict = field(default_factory=dict)
    chapter_numbering_limit: int | None = None

    def observe(self, edition, number, url):
        if number is not None and url:
            self.sources[edition].setdefault(number, url)


def backup_series(backup_db, md_status):
    series = {}
    by_dex = {}
    by_alias = defaultdict(set)
    with inventory.read_db(backup_db) as db:
        for row in db.execute("SELECT * FROM series WHERE favorite=1"):
            title = row["custom_title"] or row["title"]
            identity = inventory.title_key(title)
            if not identity:
                continue
            entry = series.setdefault(identity, Series(title))
            names = [title, row["title"]]
            entry.backup_ids.add(row["id"])
            if row["author"]:
                entry.authors.add(row["author"])
            module = inventory.MODULES.get(row["source"])
            for link, name, value in db.execute("SELECT url,name,number FROM chapters WHERE series_id=?", (row["id"],)):
                number = backup_chapter_number(module, link, name, value)
                if number is not None:
                    entry.expected.add(number)
                    if reader := saved_reader_link(link):
                        entry.saved_reader_links[number].add(reader)
            if row["source"] == "MangaDex":
                ids = inventory.GUID.findall(row["url"])
                if ids:
                    guid = ids[0].lower()
                    by_dex[guid] = identity
                    names += md_status.get(guid, {}).get("titles", [])
            for name in names:
                for alias in verified_title_keys(name):
                    entry.aliases.add(alias)
                    by_alias[alias].add(identity)
    return series, by_dex, by_alias


def add_verified_aliases(series, by_dex, by_alias, groups):
    for group in groups:
        primary = inventory.title_key(group["title"])
        if primary not in series or not group["sources"]:
            continue
        entry = series[primary]
        keys = {inventory.title_key(alias) for alias in group["aliases"]} - {primary, ""}
        retired = keys & series.keys()
        for identity in retired:
            duplicate = series.pop(identity)
            entry.backup_ids.update(duplicate.backup_ids)
            entry.expected.update(duplicate.expected)
            entry.authors.update(duplicate.authors)
            entry.aliases.update(duplicate.aliases)
            for number, links in duplicate.saved_reader_links.items():
                entry.saved_reader_links[number].update(links)
        entry.aliases.update(keys)
        entry.alias_evidence.append(group)
        for alias in entry.aliases:
            identities = by_alias.setdefault(alias, set())
            identities.difference_update(retired)
            identities.add(primary)
        for dex_id, identity in by_dex.items():
            if identity in retired:
                by_dex[dex_id] = primary


def exact_identity(title, authors, series, by_alias):
    matches = set().union(*(by_alias.get(alias, set()) for alias in verified_title_keys(title)))
    if len(matches) == 1:
        identity = next(iter(matches))
        expected = {author_key(value) for value in series[identity].authors} - {""}
        candidate = author_key(authors) if isinstance(authors, str) else ""
        if candidate and expected and not any(x in candidate or candidate in x for x in expected):
            return None
        return identity
    return None


def add_verified_chapter_equivalences(series, aliases, documents):
    for document in documents:
        for item in document.get("chapters", ()):
            identity = exact_identity(item["title"], item.get("author"), series, aliases)
            duplicate = inventory.chapter_key(item["duplicate"])
            canonical = tuple(inventory.chapter_key(number) for number in item["canonical"])
            if (identity is None or duplicate is None or not canonical or None in canonical
                    or duplicate in canonical or len(set(canonical)) != len(canonical)
                    or not item.get("comparison") or urlsplit(item["canonical_url"]).scheme != "https"):
                continue
            entry = series[identity]
            verified_editions = [
                edition for edition, chapters in entry.sources.items()
                if edition.url == item["canonical_url"] and set(canonical) <= chapters.keys()
            ]
            if len(verified_editions) == 1:
                entry.chapter_equivalences.append(ChapterEquivalence(
                    duplicate, canonical, verified_editions[0], item["comparison"],
                ))


def archived_route_files(item):
    parts = item.get("archive_parts")
    if parts is None:
        path = PureWindowsPath(item["archive_path"])
        if not (path.drive or path.root or ".." in path.parts) and path.suffix.casefold() == ".cbz":
            return {"archive_path": path.as_posix()}
        return {}
    if not isinstance(parts, list):
        return {}
    verified = []
    for part in parts:
        if not isinstance(part, dict) or not isinstance(part.get("path"), str):
            return {}
        path = PureWindowsPath(part["path"])
        if (path.drive or path.root or ".." in path.parts or path.suffix.casefold() != ".cbz"
                or type(part.get("size")) is not int or part["size"] <= 0
                or type(part.get("modified_ns")) is not int):
            return {}
        verified.append({"path": path.as_posix(), "size": part["size"], "modified_ns": part["modified_ns"]})
    return {"archive_parts": verified} if verified else {}


def archive_route_present(item, paths, part_versions):
    if "archive_parts" not in item:
        return item["archive_path"].casefold() in paths
    return all(part_versions.get(part["path"]) == (part["size"], part["modified_ns"])
               for part in item["archive_parts"])


def add_verified_archived_routes(series, aliases, documents):
    for document in documents:
        for item in document.get("chapters", ()):
            identity = exact_identity(item["title"], item.get("author"), series, aliases)
            number = inventory.chapter_key(item["number"])
            files = archived_route_files(item)
            if identity is None or number is None or not item.get("comparison") or not files:
                continue
            module = item["module"]
            series_link = inventory.normalized_key(module, item["series_link"])
            chapter_link = inventory.normalized_key(module, item["chapter_link"], chapter=True)
            if series_link and chapter_link:
                series[identity].archived_routes.append({
                    "number": number,
                    "route": (module, series_link, chapter_link),
                    **files,
                    "comparison": item["comparison"],
                })


def read_archive_number_corrections(documents):
    candidates = defaultdict(set)
    for document in documents:
        for item in document.get("archives", ()):
            path = PureWindowsPath(item["path"])
            number = inventory.chapter_key(item.get("number"))
            exclude = item.get("exclude_from_chapter_coverage") is True
            if (number is None and not exclude) or (exclude and "number" in item):
                continue
            if (item.get("comparison") and not (path.drive or path.root)
                    and ".." not in path.parts and path.suffix.casefold() == ".cbz"):
                version = (path.as_posix().casefold(), item["size"], item["modified_ns"])
                candidates[version].add(number)
    return {version: next(iter(numbers)) for version, numbers in candidates.items() if len(numbers) == 1}


def add_edition_reviews(series, aliases, documents):
    for document in documents:
        for item in document.get("chapters", ()):
            entry = exact_identity(item["title"], item.get("author"), series, aliases)
            number = inventory.chapter_key(item["number"])
            module = item["module"]
            series_link = inventory.normalized_key(module, item["series_link"])
            chapter_link = inventory.normalized_key(module, item["chapter_link"], chapter=True)
            if entry is not None and number and series_link and chapter_link and item.get("reason"):
                route = (module, series_link, chapter_link)
                series[entry].edition_reviews[number, route] = item["reason"]


def resolve_chapter_equivalences(entry):
    by_duplicate = defaultdict(dict)
    for item in entry.chapter_equivalences:
        by_duplicate[item.duplicate][(item.canonical, item.edition)] = item
    resolved = {
        number: next(iter(mapping.values()))
        for number, mapping in by_duplicate.items() if len(mapping) == 1
    }
    sources = defaultdict(set)
    for equivalence in resolved.values():
        for number in equivalence.canonical:
            sources[number].add(equivalence.edition)
    return {
        number: item for number, item in resolved.items()
        if all(part not in by_duplicate and len(sources[part]) == 1 for part in item.canonical)
    }


def verified_asura_identity(item, series, by_alias):
    route = urlsplit(item.get("site_url") or f"/comics/{item['slug']}").path.rstrip("/")
    candidates = set().union(*(by_alias.get(key, set()) for key in verified_title_keys(item["title"])))
    matches = set()
    for identity in candidates:
        for evidence in series[identity].alias_evidence:
            urls = [urlsplit(source) for source in evidence["sources"]]
            has_independent_source = any(url.scheme == "https" and url.hostname
                                         and url.hostname.removeprefix("www.") != "asurascans.com" for url in urls)
            if has_independent_source and any(
                url.scheme == "https" and url.hostname in {"asurascans.com", "www.asurascans.com"}
                and url.path.rstrip("/") == route for url in urls
            ):
                matches.add(identity)
    return next(iter(matches)) if len(matches) == 1 else None


def add_asura(series, by_alias, asura, statuses):
    for item in asura["series"]:
        if item.get("type") and str(item["type"]).casefold() not in {"comic", "comics", "manhwa", "manga", "manhua"}:
            continue
        slug = item["slug"]
        identity = exact_identity(item["title"], item["author"], series, by_alias)
        if identity is None:
            identity = verified_asura_identity(item, series, by_alias)
        if identity is None:
            identity = inventory.title_key(item["title"])
            if not identity or identity in series:
                continue
            series[identity] = Series(item["title"], aliases={identity})
            by_alias[identity].add(identity)
        entry = series[identity]
        edition = Edition("Asura Scans", ASURA, f"comics/{slug}",
                          f"https://asurascans.com/comics/{slug}")
        status = statuses.get(slug, {})
        entry.statuses[edition.url] = {
            "site": edition.site, "label": status.get("site_status"),
            "latest_upload_timestamp": status.get("site_latest_chapter_date"),
        }
        for row in item["chapters"]:
            number = inventory.chapter_key(row["number"])
            if number is not None:
                entry.expected.add(number)
            if row["premium"] is False and row["pages"] and number is not None:
                entry.observe(edition, number, row["url"])


def add_mangadex(series, by_dex, by_alias, feeds, statuses):
    for guid, chapters in feeds["series"].items():
        status = statuses.get(guid, {})
        identity = by_dex.get(guid)
        if identity is None:
            matches = set()
            for name in status.get("titles", []):
                matches.update(by_alias.get(inventory.title_key(name), ()))
            if len(matches) != 1:
                continue
            identity = next(iter(matches))
        entry = series[identity]
        edition = Edition("MangaDex", DEX, f"/title/{guid}", f"https://mangadex.org/title/{guid}")
        entry.statuses[edition.url] = {
            "site": edition.site, "label": status.get("site_status"),
            "catalog_record_updated": status.get("metadata_updated"),
            "declared_final_chapter": status.get("declared_final_chapter"),
        }
        chapters = sorted(chapters, key=lambda row: (
            not any("asura" in (group or "").casefold() for group in row.get("groups", [])),
            row["id"],
        ))
        for row in chapters:
            number = inventory.chapter_key(row["number"])
            if number is not None:
                entry.expected.add(number)
            if (row["language"] == "en" and row["pages"] and not row["external_url"]
                    and number is not None):
                entry.observe(edition, number, row["id"])
            if number and row["external_url"] and urlsplit(row["external_url"]).scheme == "https":
                entry.direct_links[number].add(row["external_url"])


def add_observations(series, by_alias, probes):
    cases = {}
    for case in probes["cases"]:
        module = case["module"]
        cases[module, inventory.normalized_key(module, case["link"])] = case
    for result in probes["results"]:
        module = result["module"]
        case = cases.get((module, inventory.normalized_key(module, result["link"])))
        if case is None or not result["title"] or result["result"] not in ("0", "true"):
            continue
        title = result["title"]
        if module == XCOMIC:
            if not title.endswith(" [EN]"):
                continue
            title = title.removesuffix(" [EN]")
        author = result["author"]
        author = case.get("verified_author_aliases", {}).get(inventory.title_key(author), author)
        wanted = case["wanted_key"]
        if wanted not in series and len(identities := by_alias.get(wanted, ())) == 1:
            wanted = next(iter(identities))
        names = [title, *re.split(r"[,;]", result.get("alternate_titles", ""))]
        if module == XCOMIC and inventory.title_key(title) == inventory.title_key(case.get("title", "")):
            names.extend(case.get("catalog_aliases", ()))
        reported = {identity for name in names
                    if (identity := exact_identity(name.strip(), author, series, by_alias)) is not None}
        if reported != {wanted} or wanted not in series:
            continue
        entry = series[wanted]
        edition = Edition(case["site"], module, case["link"], case["url"])
        native_status = result.get("site_status")
        entry.statuses[edition.url] = {"site": edition.site, "label": FMD2_STATUS.get(str(native_status), native_status)}
        # Some publishers use episode IDs that also count notices and afterwords.
        numbering = result.get("verified_chapter_numbers", {})
        for chapter, title in result["chapters"]:
            number = inventory.chapter_key(numbering.get(chapter)) or observed_number(module, chapter, title)
            if number is not None:
                entry.expected.add(number)
                entry.observe(edition, number, chapter)


def display_ranges(numbers):
    ints = sorted(int(x) for x in numbers if "." not in x)
    decimals = sorted((x for x in numbers if "." in x), key=inventory.chapter_order)
    runs = []
    for i in ints:
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return [str(a) if a == b else f"{a}–{b}" for a, b in runs] + decimals


def canonical_label(label):
    value = inventory.title_key(label or "")
    return {
        "ongoing": "ongoing", "releasing": "ongoing", "serializing": "ongoing",
        "complete": "completed", "completed": "completed", "finished": "completed",
        "hiatus": "hiatus", "onhiatus": "hiatus", "cancelled": "cancelled", "canceled": "cancelled",
    }.get(value)


def construct_plan(series, catalog, archive_db, snapshot, historical_roots, other_archive_root,
                   alternates=None, include_dormant=True, number_corrections=None, source_holds=None):
    source_holds = source_holds or {}
    paths, by_title, uncertain = inventory.read_archive_paths(
        archive_db, snapshot, other_archive_root, number_corrections,
    )
    cited_archive_parts = {part["path"] for entry in series.values() for item in entry.archived_routes
                           for part in item.get("archive_parts", ())}
    part_versions = inventory.archive_part_versions(archive_db, cited_archive_parts)
    aliases, pending, confirmed, corrections, recorded = inventory.existing_fmd(
        paths, snapshot, historical_roots, include_dormant,
    )
    results = []
    new_tasks = []
    filenames = {}
    totals = Counter()
    choices = Counter()
    folder_counts = Counter(inventory.safe_folder(item.title).casefold() for item in series.values())
    for identity, entry in sorted(series.items(), key=lambda pair: pair[1].title.casefold()):
        folder = inventory.safe_folder(entry.title)
        site_order = sorted(entry.sources, key=lambda edition: (
            PREFERENCE.get(edition.site, 99), -len(entry.sources[edition]), edition.link,
        ))
        alias_keys = set(entry.aliases)
        for edition in site_order:
            alias_keys |= aliases[edition.module, inventory.normalized_key(edition.module, edition.link)]
        archive_chapters = set().union(*(by_title.get(alias, set()) for alias in alias_keys))
        picks = defaultdict(list)
        staged = defaultdict(list)
        reasons = Counter()
        pending_lookup = {
            (edition, number): (edition.module, inventory.normalized_key(edition.module, edition.link),
                                inventory.normalized_key(edition.module, chapter, chapter=True))
            for edition, chapters in entry.sources.items() for number, chapter in chapters.items()
        }
        verified_archived_routes = {(item["number"], item["route"]): item for item in entry.archived_routes
                                    if archive_route_present(item, paths, part_versions)}
        equivalents = resolve_chapter_equivalences(entry)
        canonical_editions = {
            number: item.edition for item in equivalents.values() for number in item.canonical
        }
        possibly_archived_equivalents = {
            part for number, item in equivalents.items() if number in archive_chapters for part in item.canonical
        }
        unresolved = []
        held_only = []
        archive_candidates_without_source = []
        alternate_editions_needing_review = {}
        observed_editions_under_review = {}
        numbering_review = []
        cover = [
            {"site": edition.site, "url": edition.url,
             "count": len(entry.sources[edition]), "furthest": max(entry.sources[edition], key=inventory.chapter_order),
             "chapter_ranges": display_ranges(entry.sources[edition]),
             "largest_gap": analyze_chapter_coverage([float(n) for n in entry.sources[edition]]).largest_gap,
             **({"hold_reason": source_holds[edition.module]["reason"]} if edition.module in source_holds else {})}
            for edition in site_order if entry.sources[edition]
        ]
        live_sites = {row["site"] for row in cover if "hold_reason" not in row}
        for number in sorted(entry.expected, key=inventory.chapter_order):
            choices_for_number = ([canonical_editions[number]] if number in canonical_editions else
                                  [edition for edition in site_order if number in entry.sources[edition]])
            unarchived = [edition for edition in choices_for_number
                          if (number, pending_lookup[edition, number]) not in verified_archived_routes]
            if len(unarchived) < len(choices_for_number):
                if unarchived:
                    alternate_editions_needing_review[number] = [edition.url for edition in unarchived]
                    reasons["needs_archive_edition_review"] += 1
                else:
                    reasons["verified_archived_edition"] += 1
                continue
            if (entry.chapter_numbering_limit is not None
                    and inventory.chapter_order(number)[0] > entry.chapter_numbering_limit):
                numbering_review.append(number)
                reasons["needs_chapter_numbering_review"] += 1
                continue
            if number in equivalents:
                reasons["same_chapter_in_verified_edition"] += 1
                continue
            reviewed = {
                edition: entry.edition_reviews[number, pending_lookup[edition, number]]
                for edition in choices_for_number if (number, pending_lookup[edition, number]) in entry.edition_reviews
            }
            if reviewed:
                observed_editions_under_review[number] = [
                    {"site": edition.site, "url": edition.url, "chapter": entry.sources[edition][number], "reason": reason}
                    for edition, reason in reviewed.items()
                ]
                choices_for_number = [edition for edition in choices_for_number if edition not in reviewed]
                if not choices_for_number:
                    reasons["needs_archive_edition_review"] += 1
                    continue
            has_archive_candidate = number in archive_chapters or number in possibly_archived_equivalents
            has_verified_archive = any(pending_lookup[e, number] in confirmed for e in choices_for_number)
            has_catalog_route = bool(choices_for_number)
            choices_for_number = [edition for edition in choices_for_number if edition.module not in source_holds]
            if not choices_for_number:
                if has_verified_archive:
                    reasons["verified_archive"] += 1
                elif has_archive_candidate:
                    archive_candidates_without_source.append(number)
                    reasons["archive_candidate_without_live_source"] += 1
                else:
                    unresolved.append(number)
                    if has_catalog_route:
                        held_only.append(number)
                    reasons["source_held" if has_catalog_route else "no_live_source"] += 1
                continue
            sampled_site = entry.image_samples.get(number, {}).get("higher_resolution_source")
            edition = next((row for row in choices_for_number if row.site == sampled_site),
                           choices_for_number[0])
            picks[edition].append(number)
            whole, _, decimal = number.partition(".")
            suffix = whole.zfill(4) + (("." + decimal) if decimal else "")
            filename = f"{folder} -.- Ch{suffix}"
            if alternates is not None and folder and folder_counts[folder.casefold()] == 1 and len(choices_for_number) > 1:
                alternates[f"{folder}/{filename}".casefold()] = [
                    {"module": option.module, "link": option.link,
                     "chapter": entry.sources[option][number], "site": option.site}
                    for option in [edition, *(option for option in choices_for_number if option != edition)]
                ]
            if has_verified_archive:
                reasons["verified_archive"] += 1
            elif any(pending_lookup[e, number] in pending for e in choices_for_number):
                reasons["already_in_fmd_queue"] += 1
            elif has_archive_candidate or None in archive_chapters or alias_keys & uncertain:
                reasons["possible_archive_match"] += 1
            elif (not folder or filenames.get(folder.casefold(), identity) != identity):
                reasons["needs_title_review"] += 1
            else:
                filenames[folder.casefold()] = identity
                staged[edition].append([entry.sources[edition][number], filename])
                choices[edition.site] += 1
                reasons["paused"] += 1
        for edition, chapters in staged.items():
            new_tasks.append(dict(module=edition.module, link=edition.link, title=entry.title,
                                  folder=folder, chapters=chapters, source=edition.site))
        candidates = []
        if unresolved or not live_sites:
            mapped = {}
            for key in alias_keys | {identity}:
                for candidate in catalog["matches"].get(key, []):
                    if (candidate["site"] not in live_sites and candidate.get("module") not in source_holds
                            and candidate["author_match"] is not False):
                        mapped[candidate["url"]] = candidate
            candidates = list(mapped.values())
        public_labels = {
            label for evidence in entry.statuses.values()
            if (label := canonical_label(evidence.get("label")))
        }
        highest = max((number for chapters in entry.sources.values() for number in chapters),
                      key=inventory.chapter_order, default=None)
        results.append({
            "title": entry.title, "backup_favorite": bool(entry.backup_ids),
            "confirmed_aliases": entry.alias_evidence,
            "verified_chapter_equivalences": [
                {"duplicate": number, "canonical": item.canonical, "canonical_url": item.edition.url,
                 "comparison": item.comparison}
                for number, item in sorted(equivalents.items(), key=lambda pair: inventory.chapter_order(pair[0]))
            ],
            "verified_archived_routes": list(verified_archived_routes.values()),
            "expected_number_count": len(entry.expected), "observed_coverage": cover,
            "preferred_source_ranges": [
                {"site": edition.site, "url": edition.url, "chapters": display_ranges(numbers)}
                for edition, numbers in picks.items()
            ],
            "chapters_without_live_coverage": display_ranges(unresolved),
            "chapters_with_only_held_sources": display_ranges(held_only),
            "archive_candidate_chapters_without_live_coverage": display_ranges(archive_candidates_without_source),
            "alternate_editions_needing_archive_review": alternate_editions_needing_review,
            "observed_editions_under_review": observed_editions_under_review,
            "chapters_needing_numbering_review": display_ranges(numbering_review),
            "direct_external_links_for_gaps": {
                number: sorted(entry.direct_links[number])
                for number in unresolved if number in entry.direct_links
            },
            "saved_reader_links_to_verify": {
                number: sorted(entry.saved_reader_links[number])
                for number in (*unresolved, *archive_candidates_without_source) if number in entry.saved_reader_links
            },
            "same_chapter_image_samples": list(entry.image_samples.values()),
            "catalog_sites_to_check": candidates,
            "source_labels": [{"url": url, **evidence} for url, evidence in entry.statuses.items()],
            "source_labels_conflict": len(public_labels) > 1,
            "observed_number_above_declared_final_chapter": bool(highest and any(
                (number := inventory.chapter_key(evidence.get("declared_final_chapter"))) is not None
                and inventory.chapter_order(highest) > inventory.chapter_order(number)
                for evidence in entry.statuses.values()
            )),
            "publication_status": "Not confirmed by a publisher or creator",
            "counts": dict(reasons),
        })
        totals.update(reasons)
    plan = {
        "new_tasks": new_tasks, "existing_tasks": corrections,
        "known_archives": [
            {"module": module, "link": link, "chapters": sorted(chapters)}
            for (module, link), chapters in sorted(recorded.items())
        ],
    }
    return plan, results, {
        "titles": len(results),
        "titles_with_live_coverage": sum(
            any("hold_reason" not in site for site in row["observed_coverage"]) for row in results
        ),
        "titles_with_multiple_live_sources": sum(
            sum("hold_reason" not in site for site in row["observed_coverage"]) > 1 for row in results
        ),
        "titles_with_additional_catalog_leads": sum(bool(row["catalog_sites_to_check"]) for row in results),
        "titles_with_direct_external_links_for_gaps": sum(
            bool(row["direct_external_links_for_gaps"]) for row in results
        ),
        "titles_with_conflicting_source_labels": sum(row["source_labels_conflict"] for row in results),
        "paused_tasks": len(new_tasks), "chapters": dict(totals),
        "paused_chapters_by_source": dict(choices),
    }


def read_evidence(directory, pattern):
    for path in sorted(directory.glob(pattern)):
        yield json.loads(path.read_text(encoding="utf-8-sig"))


def verified_publisher_editions(series, aliases, documents):
    for document in documents:
        for item in document["editions"]:
            identity = exact_identity(item["library_title"], item.get("author"), series, aliases)
            url = urlsplit(item["url"])
            if identity is not None and url.scheme == "https" and url.hostname:
                yield identity, item


def apply_publisher_numbering_limits(series, aliases, documents):
    limits = defaultdict(set)
    for identity, item in verified_publisher_editions(series, aliases, documents):
        limit = item.get("chapter_numbering_limit")
        if type(limit) is int and limit >= 0:
            limits[identity].add(limit)
    for identity, values in limits.items():
        if len(values) == 1:
            series[identity].chapter_numbering_limit = next(iter(values))


def add_verified_publisher_status(report, series, aliases, documents):
    by_title = defaultdict(dict)
    for identity, item in verified_publisher_editions(series, aliases, documents):
        note = {key: value for key, value in item.items() if key != "library_title"}
        by_title[series[identity].title][item["url"]] = note

    for row in report:
        evidence = list(by_title.get(row["title"], {}).values())
        if evidence:
            row.setdefault("publisher_evidence", []).extend(evidence)
            statements = list(dict.fromkeys(item["publication_status"] for item in evidence
                                            if item.get("publication_status")))
            if statements:
                row["publication_status"] = " ".join(statements)


def plan_library(backup_db, archive_db, snapshot, evidence, output, historical_roots,
                 other_archive_root=None, include_dormant=True, source_holds=None):
    status_dex = {}
    status_asura = {}
    for document in read_evidence(evidence, "site-status*.json"):
        status_dex.update(document.get("mangadex", {}))
        status_asura.update(document.get("asura", {}))
    feeds = {}
    for document in read_evidence(evidence, "mangadex*-live.json"):
        feeds.update(document.get("series", {}))
    asura = next(read_evidence(evidence, "asura-live.json"), {"series": []})
    catalog = next(read_evidence(evidence, "alternate-catalog-matches.json"), {"matches": {}})
    probe_evidence = {"cases": [], "results": []}
    for document in read_evidence(evidence, "fmd2-live-observations*.json"):
        probe_evidence["cases"].extend(document.get("cases", ()))
        probe_evidence["results"].extend(document.get("results", ()))
    series, dex_ids, aliases = backup_series(backup_db, status_dex)
    for document in read_evidence(evidence, "verified-series-aliases*.json"):
        add_verified_aliases(series, dex_ids, aliases, document["groups"])
    add_asura(series, aliases, asura, status_asura)
    for title_key, matches in catalog["matches"].items():
        keys = aliases.get(title_key, ())
        if len(keys) != 1:
            continue
        candidates = {
            guid.lower()
            for item in matches if item["module"] == DEX and item["author_match"] is not False
            for guid in inventory.GUID.findall(item["link"])
        }
        if len(candidates) == 1:
            dex_ids.setdefault(next(iter(candidates)), next(iter(keys)))
    add_mangadex(series, dex_ids, aliases, {"series": feeds}, status_dex)
    add_observations(series, aliases, probe_evidence)
    publisher_documents = list(read_evidence(evidence, "verified-publisher-status*.json"))
    apply_publisher_numbering_limits(series, aliases, publisher_documents)
    add_verified_chapter_equivalences(series, aliases, read_evidence(evidence, "verified-chapter-equivalences*.json"))
    add_verified_archived_routes(series, aliases, read_evidence(evidence, "verified-archived-routes*.json"))
    add_edition_reviews(series, aliases, read_evidence(evidence, "observed-edition-review*.json"))
    for samples in read_evidence(evidence, "same-chapter-quality*.json"):
        for sample in samples:
            identity = exact_identity(sample["title"], None, series, aliases)
            number = inventory.chapter_key(sample["number"])
            if identity is not None and number is not None:
                series[identity].image_samples[number] = sample
    alternates = {}
    plan, report, summary = construct_plan(
        series, catalog, archive_db, snapshot, historical_roots, other_archive_root, alternates, include_dormant,
        number_corrections=read_archive_number_corrections(read_evidence(evidence, "verified-archive-number-corrections*.json")),
        source_holds=source_holds,
    )
    if not include_dormant:
        plan["recheck_dormant"] = True
    publisher_by_title = defaultdict(list)
    for document in read_evidence(evidence, "manga-up-publisher*.json"):
        for publisher in document["manga_up"].values():
            if "error" not in publisher:
                for title in publisher["library_titles"]:
                    publisher_by_title[title].append({
                        key: publisher[key] for key in (
                            "title", "url", "completed", "final_chapter", "latest_published", "next_update",
                        )
                    })
    for row in report:
        editions = publisher_by_title.get(row["title"])
        if editions:
            row["publisher_evidence"] = editions
            if len(editions) == 1:
                official = editions[0]
                if official["completed"]:
                    row["publication_status"] = "Manga UP! marks the linked English edition completed"
                elif official["next_update"]:
                    row["publication_status"] = f"Manga UP! lists an English release. {official['next_update']}"
    add_verified_publisher_status(report, series, aliases, publisher_documents)
    summary["indexed_mangadex_feeds"] = len(feeds)
    summary["indexed_asura_series"] = len(asura["series"])
    summary["recorded_fmd2_probes"] = len(probe_evidence["results"])
    output.mkdir(parents=True, exist_ok=True)
    for name, document in (
        ("paused-fmd2-queue.json", plan), ("source-coverage.json", report),
        ("source-coverage-summary.json", summary),
        ("source-alternates.json", alternates),
    ):
        (output / name).write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
