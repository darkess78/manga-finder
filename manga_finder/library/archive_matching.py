import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path, PureWindowsPath
from urllib.parse import parse_qs, unquote, urlsplit

from ..matching import exact_title_key as title_key


MANGADEX = "d07c9c2425764da8ba056505f57cf40c"
TAPAS = "9f2d722f3e90432ba913d5bdddc048b4"
MODULES = {
    "MangaDex": MANGADEX,
    "MangaK": "85451defbfe64c5a942990c72ed86fed",
    "Asura Scans": "7103ae6839ea46ec80cdfc2c4b37c803",
    "Mangahere": "8e7bd7b38aa041aa9bc1bddeec33b6f4",
    "MangaFox": "0d3653a8d9b747a381374f32e0a1641e",
    "Webtoons.com": "18f636ec7fdf47fabe95d940ad0b548f",
    "XComic": "54f7ea4222e84dec965f2171c555292a",
    "Zinmanga": "8f7396a288e947bba73556c9b0ec41d4",
}
GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
CHAPTER = re.compile(r"(?:^|[^a-z])ch(?:apter)?[ ._-]*(\d+(?:[.,]\d+)?)(?![a-z0-9]|[.,]\d)", re.I)
CHAPTER_NUMBER = re.compile(r"([0-9]{1,20})(?:[.,]([0-9]{1,20}))?")
ARCHIVE_VOLUME_PREFIX = re.compile(r"(?:^|_)vol\.\d+(?:[.,]\d+)?\s*$", re.I)
NUMBERED_ARCHIVE_CAPTION = re.compile(
    r"^ - \d+(?:[.,]\d+)?(?:%\s|-[^\W\d_]|\s+(?!(?:and|to|through)\b)[^\W\d_])",
    re.I,
)
ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def read_db(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return closing(db)


def safe_folder(title):
    # Keep room for the repeated series title and the chapter number in Windows paths.
    folder = ILLEGAL.sub("_", title).strip(" .")[:95].rstrip(" .")
    if PureWindowsPath(folder).is_reserved():
        return "_" + folder
    return folder


def safe_existing_path(saveto, name, historical_roots):
    path = PureWindowsPath(saveto)
    for root in historical_roots:
        if path.is_relative_to(root):
            return (path.relative_to(root) / (name + ".cbz")).as_posix().casefold()
    return None


def chapter_key(value):
    match = CHAPTER_NUMBER.fullmatch(str(value).strip())
    if not match:
        return None
    whole, part = match.groups()
    whole = int(whole)
    if whole >= 1_000_000:
        return None
    if part and int(part):
        return f"{whole}.{part}"
    return str(whole)


def chapter_order(number):
    whole, _, part = number.partition(".")
    return int(whole), int(part or 0), len(part), part


def number_key(number):
    if number is None or not 0 <= number < 1_000_000:
        return None
    return chapter_key(format(Decimal(f"{number:.7g}"), "f"))


def archive_number(filename):
    stem = Path(filename).stem.rsplit(" -.- ", 1)[-1]
    values = list(CHAPTER.finditer(stem))
    if len(values) != 1:
        return None
    chapter = values[0]
    tail = stem[chapter.end():]
    if re.match(r"^[.\d]", tail):
        return None
    if re.match(r"^\s*(?:-|–|to)\s*\d", tail, re.I):
        # A volume-prefixed chapter export can have a title such as "1-on-1 in the Ward".
        if not (ARCHIVE_VOLUME_PREFIX.search(stem[:chapter.start()]) and NUMBERED_ARCHIVE_CAPTION.match(tail)):
            return None
    return chapter_key(chapter[1])


def normalized_key(module, value, chapter=False):
    url = urlsplit(value.strip())
    path = unquote(url.path).strip("/")
    if module == MANGADEX:
        ids = GUID.findall(path)
        if ids:
            return ids[0].lower() if chapter else "title/" + ids[0].lower()
        return ""
    if module in (MODULES["Mangahere"], MODULES["MangaFox"]) and chapter:
        path = re.sub(r"1\.html$", "", path).rstrip("/")
    if module == TAPAS and chapter:
        episode = re.fullmatch(r"(?:episode/)?([0-9]+)", path)
        if episode:
            return "episode/" + episode[1]
    query = url.query
    if module == MODULES["Webtoons.com"]:
        params = parse_qs(query)
        ids = params.get("title_no", [])
        if ids and not chapter:
            return "title_no=" + ids[0]
        if ids and params.get("episode_no"):
            return "title_no=" + ids[0] + "&episode_no=" + params["episode_no"][0]
    if module == MODULES["Asura Scans"]:
        parts = path.split("/")
        if not chapter and len(parts) >= 2:
            return "comics/" + parts[-1].casefold()
        if chapter and len(parts) in (3, 4) and parts[-2] in ("chapter", "chapters"):
            return parts[-3].casefold() + "/chapters/" + parts[-1]
    return (path + ("?" + query if query else "")).casefold()


def read_archive_paths(nas_db, snapshot, other_archive_root=None, number_corrections=None):
    paths = set()
    by_title = defaultdict(set)
    uncertain = set()
    number_corrections = number_corrections or {}
    with read_db(nas_db) as nas:
        has_metadata = nas.execute(
            "SELECT 1 FROM sqlite_master WHERE name='archive_chapter_metadata'"
        ).fetchone()
        metadata = {
            (path, size, modified): chapter for path, size, modified, chapter in nas.execute(
                "SELECT path,size,modified_ns,chapter FROM archive_chapter_metadata WHERE chapter IS NOT NULL"
            )
        } if has_metadata else {}
        for path, folder, filename, size, modified in nas.execute(
            "SELECT path,folder,filename,size,modified_ns FROM archives WHERE size>0"
        ):
            path_key = path.casefold()
            version = (path_key, size, modified)
            if version in number_corrections and number_corrections[version] is None:
                continue
            corrected_number = number_corrections.get(version)
            if corrected_number is None:
                paths.add(path_key)
            key = title_key(folder)
            if key:
                number = corrected_number or archive_number(filename) or metadata.get((path, size, modified))
                by_title[key].add(number)
                if len(Path(path).parts) > 2 and number is None:
                    uncertain.add(key)
    local_files = other_archive_root.rglob("*.cbz") if other_archive_root else ()
    for path in local_files:
        relative = path.relative_to(other_archive_root)
        paths.add(relative.as_posix().casefold())
        if len(relative.parts) > 1:
            by_title[title_key(relative.parts[0])].add(archive_number(path.name))
    remote_catalog = snapshot / "streampc-files.json"
    remote_files = json.loads(remote_catalog.read_text(encoding="utf-8")) if remote_catalog.is_file() else []
    for path in remote_files:
        if not path.lower().endswith(".cbz"):
            continue
        paths.add(path.casefold())
        relative = Path(path)
        if len(relative.parts) > 1:
            by_title[title_key(relative.parts[0])].add(archive_number(relative.name))
    return paths, by_title, uncertain


def archive_part_versions(nas_db, paths):
    if not paths:
        return {}
    with read_db(nas_db) as nas:
        return {
            path: (row[0], row[1])
            for path in paths
            if (row := nas.execute("SELECT size,modified_ns FROM archives WHERE path=?", (path,)).fetchone())
        }


def existing_fmd(paths, snapshot, historical_roots, include_dormant=True):
    aliases = defaultdict(set)
    pending = set()
    claims = defaultdict(set)
    claim_links = defaultdict(set)
    queue = []
    with read_db(snapshot / "favorites.db") as db:
        for module, link, title in db.execute("SELECT moduleid,link,title FROM favorites"):
            aliases[module, normalized_key(module, link)].add(title_key(title))
    with read_db(snapshot / "downloads.db") as db:
        for row in db.execute("SELECT * FROM downloads"):
            module = row["moduleid"]
            series = normalized_key(module, row["link"])
            if not series:
                continue
            aliases[module, series].add(title_key(row["title"]))
            links = row["chapterslinks"].splitlines()
            names = row["chaptersnames"].splitlines()
            flags = row["chaptersstatus"].splitlines()
            if len(names) != len(links):
                continue
            status = row["taskstatus"]
            queued = status != 4 and (include_dormant or status not in (0, 6, 7))
            for index, (link, name) in enumerate(zip(links, names)):
                chapter = normalized_key(module, link, chapter=True)
                if not chapter:
                    continue
                key = (module, series, chapter)
                is_done = index < len(flags) and flags[index] == "D"
                path = safe_existing_path(row["saveto"], name, historical_roots)
                if is_done and path in paths:
                    claims[path].add(key)
                    claim_links[path].add((module, row["link"], link))
                if queued:
                    pending.add(key)
            if status in (0, 7):
                queue.append(dict(row))
    confirmed = {next(iter(claim)) for claim in claims.values() if len(claim) == 1}
    corrections = []
    recorded = defaultdict(set)
    for path, claim in claims.items():
        if len(claim) == 1:
            for module, link, chapter_link in claim_links[path]:
                recorded[module, link].add(chapter_link)
    for row in queue:
        module, link = row["moduleid"], row["link"]
        series = normalized_key(module, link)
        links = row["chapterslinks"].splitlines()
        existing = [
            chapter for chapter in links
            if (module, series, normalized_key(module, chapter, chapter=True)) in confirmed
        ]
        if existing:
            corrections.append({"id": row["id"], "expected": links, "skip": existing})
            recorded[module, link].update(existing)
    return aliases, pending, confirmed, corrections, recorded
