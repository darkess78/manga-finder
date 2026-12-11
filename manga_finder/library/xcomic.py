import re
from collections import Counter
from itertools import islice
from urllib.error import HTTPError

from bs4 import BeautifulSoup

from ..matching import exact_title_key, verified_title_keys
from .archive_matching import MODULES, chapter_order
from .catalogs import CatalogClient, save


BASE = "https://xcomic.me"
MODULE = MODULES["XComic"]
TITLE_PATH = re.compile(r"/title/[a-z0-9]+")
EDITION_PATH = re.compile(r"/source/[a-z0-9]+")
CATALOG_COUNT = re.compile(r"\b(\d+) chapters?\b", re.IGNORECASE)
CATALOG_LATEST = re.compile(r"\b(?:chapter|ch\.?)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
OFFICIAL_MARKER = re.compile(r"\s*[\[\(«]official[\]\)»]$", re.IGNORECASE)


def title_paths(page, wanted, *, primary_only=False):
    paths = set()
    for link in page.select('a.link[href^="/title/"]'):
        path = link["href"]
        if not TITLE_PATH.fullmatch(path):
            continue
        card = link.parent
        names = [link.get_text(" ", strip=True)]
        aliases = card.find_next_sibling("div")
        if not primary_only and aliases and "opacity-60" in aliases.get("class", ()):
            names += [part.get_text(" ", strip=True) for part in aliases.find_all("span", recursive=False)]
        if wanted.intersection(map(exact_title_key, names)):
            paths.add(path)
    return paths


def catalog_metadata(link):
    for container in islice(link.parents, 3):
        if len(container.select('a[href^="/source/"]')) != 1:
            break
        text = container.get_text(" ", strip=True)
        if count := CATALOG_COUNT.search(text):
            latest = CATALOG_LATEST.search(text)
            return int(count[1]), latest[1] if latest else ""
    return 0, ""


def english_editions(page, wanted_title):
    heading = page.find("h1")
    if heading is None:
        return []
    names = [heading.get_text(" ", strip=True)]
    for aliases in page.find_all("span", class_="group-hover:text-accent"):
        names.extend(n.get_text(" ", strip=True) for n in aliases.find_all("span", recursive=False))
    aliases = {exact_title_key(name) for name in names}
    if not verified_title_keys(wanted_title).intersection(aliases):
        return []
    cases = {}
    for link in page.select('a[href^="/source/"]'):
        path = link["href"]
        title = link.get_text(" ", strip=True)
        language = link.find_previous_sibling("span")
        if (not EDITION_PATH.fullmatch(path) or language is None or language.get_text(strip=True) != "🇬🇧"
                or exact_title_key(OFFICIAL_MARKER.sub("", title)) not in aliases):
            continue
        count, latest = catalog_metadata(link)
        cases.setdefault(path, {
            "site": "XComic", "module": MODULE, "link": path, "url": BASE + path,
            "title": title, "wanted_title": wanted_title, "wanted_key": exact_title_key(wanted_title),
            "catalog_aliases": names, "file": "XComic.lua",
            "reported_chapter_count": count, "reported_latest_chapter": latest,
        })
    return list(cases.values())


def prioritize(editions):
    if not editions:
        return []
    by_count = sorted(editions, key=lambda case: -case["reported_chapter_count"])
    by_latest = sorted(editions, key=lambda case: chapter_order(case["reported_latest_chapter"] or "0"), reverse=True)
    official = [case for case in by_count if OFFICIAL_MARKER.search(case["title"])]
    ordered = [by_count[0], by_latest[0], *official, *by_count, *by_latest]
    return list({case["link"]: case for case in ordered}.values())


def discover(progress, output, limit, per_title, previous=(), coverage=()):
    if limit < 1 or per_title < 1:
        raise ValueError("XComic lookup limits must be positive")
    pending = Counter(row["title"] for row in progress["needs_followup"]
                      if row["result"] in {"source_held", "download_failed"})
    for row in coverage:
        gaps = row["counts"].get("no_live_source", 0)
        if gaps:
            pending[row["title"]] = max(pending[row["title"]], gaps)
    seen = {row["link"] for row in previous if row["module"] == MODULE}
    client = CatalogClient(0.7)
    cases = []
    for index, (title, _) in enumerate(pending.most_common(limit), start=1):
        try:
            search = BeautifulSoup(client.get(BASE + "/search", {"word": title}, html=True), "html.parser")
            paths = title_paths(search, {exact_title_key(title)}, primary_only=True)
            if not paths:
                paths = title_paths(search, verified_title_keys(title))
            if len(paths) != 1:
                continue
            page = BeautifulSoup(client.get(BASE + next(iter(paths)), html=True), "html.parser")
        except OSError as error:
            print(f"XComic search request failed: {type(error).__name__} ({getattr(error, 'code', '')})", flush=True)
            if isinstance(error, HTTPError) and error.code in {403, 429}:
                break
            continue
        available = [case for case in english_editions(page, title) if case["link"] not in seen]
        selected = prioritize(available)[:per_title]
        seen.update(case["link"] for case in selected)
        cases.extend(selected)
        if index % 10 == 0:
            print(f"XComic titles checked: {index}; editions found: {len(cases)}", flush=True)
    save(output, cases)
    print(f"Saved {len(cases)} XComic editions for native FMD2 checks.", flush=True)
