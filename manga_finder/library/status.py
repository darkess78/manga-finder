import json
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .catalogs import ASURA_API, MANGADEX_API, CatalogClient, save


MANGA_UP = "https://global.manga-up.com"
MANGA_UP_PATH = re.compile(r"/manga/(\d+)/(\d+)/?")
NEXT_PAGE = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)


def fetch_status_evidence(ids_path, output):
    client = CatalogClient(0.7)
    ids = list(dict.fromkeys(ids_path.read_text(encoding="utf-8-sig").split()))
    dex = {}
    for offset in range(0, len(ids), 100):
        data = client.get(
            f"{MANGADEX_API}/manga",
            {"ids[]": ids[offset:offset + 100], "limit": 100,
             "contentRating[]": ["safe", "suggestive", "erotica", "pornographic"]},
        )["data"]
        for item in data:
            attrs = item["attributes"]
            dex[item["id"]] = {
                "titles": list(attrs["title"].values())
                + [title for row in attrs["altTitles"] for title in row.values()],
                "site_status": attrs.get("status"), "metadata_updated": attrs.get("updatedAt"),
                "declared_final_chapter": attrs.get("lastChapter"),
                "external_identifiers": attrs.get("links"),
            }
    asura = {}
    offset = 0
    while True:
        data = client.get(ASURA_API, {"sort": "newest", "order": "desc", "limit": 20, "offset": offset})
        for item in data["data"]:
            asura[item["slug"]] = {
                "title": item["title"], "site_status": item.get("status"),
                "site_latest_chapter_date": item.get("last_chapter_at"),
                "series_type": item.get("type"), "public_url": item.get("public_url"),
            }
        offset += len(data["data"])
        if data["meta"].get("has_more") is False or offset >= data["meta"]["total"]:
            break
        if not data["data"]:
            raise RuntimeError("Incomplete Asura status catalog")
    save(output, {"checked_at": datetime.now(timezone.utc).isoformat(), "mangadex": dex, "asura": asura})
    print(f"Recorded site labels for {len(dex)} MangaDex and {len(asura)} Asura series.", flush=True)


def manga_up_targets(coverage):
    targets = defaultdict(lambda: {"titles": set(), "chapters": set()})
    for row in coverage:
        for links in row["direct_external_links_for_gaps"].values():
            for link in links:
                url = urlsplit(link)
                match = MANGA_UP_PATH.fullmatch(url.path)
                if url.scheme == "https" and url.netloc == "global.manga-up.com" and match:
                    series, chapter = match.groups()
                    targets[series]["titles"].add(row["title"])
                    targets[series]["chapters"].add(chapter)
    return targets


def read_manga_up_catalog(html, chapter_ids, as_of=None):
    as_of = as_of or datetime.now(timezone.utc).date()
    script = NEXT_PAGE.search(html)
    if not script:
        raise ValueError("Manga UP! did not return a public catalog page")
    data = json.loads(script[1])["props"]["pageProps"]["data"]
    if not data:
        raise ValueError("Manga UP! catalog has no title data")
    tags = {item["name"] for item in data["tags"]}
    chapters = {}
    latest = None
    finale = None
    for item in data["chapters"]:
        identifier = str(item["id"])
        published = item.get("published")
        released = published and datetime.strptime(published, "%b %d, %Y").date() <= as_of
        public_free = item.get("consumptionType") == 3 and not item.get("price") and released
        if identifier in chapter_ids:
            chapters[identifier] = {
                "label": item["mainName"], "published": published,
                "catalog_access": "free" if public_free else ("member_or_locked" if released else "scheduled"),
            }
        if released and latest is None:
            latest = {"label": item["mainName"], "published": published}
        if released and item.get("isFinalChapter"):
            finale = item["mainName"]
    return {
        "title": data["titleName"], "author": data.get("authorName"),
        "completed": "Completed" in tags or finale is not None, "final_chapter": finale,
        "latest_published": latest, "next_update": data.get("nextUpdateInfo"), "linked_chapters": chapters,
    }


def fetch_manga_up_evidence(coverage, output):
    results = {}
    targets = manga_up_targets(coverage)
    for series, target in targets.items():
        url = f"{MANGA_UP}/manga/{series}"
        note = {"url": url, "library_titles": sorted(target["titles"])}
        try:
            request = Request(url, headers={"User-Agent": "manga-finder catalog verification"})
            with urlopen(request, timeout=15) as response:
                ceiling = 8 * 1024**2
                page = response.read(ceiling + 1)
            if len(page) > ceiling:
                raise ValueError("Manga UP! catalog page exceeds the size limit")
            note.update(read_manga_up_catalog(page.decode("utf-8"), target["chapters"]))
        except (OSError, ValueError, KeyError) as error:
            note["error"] = str(error)
        results[series] = note
        if len(results) % 20 == 0:
            print(f"Checked {len(results)} of {len(targets)} Manga UP! catalogs.", flush=True)
        time.sleep(0.6)
    save(output, {"checked_at": datetime.now(timezone.utc).isoformat(), "manga_up": results})
    print(f"Recorded {len(results)} Manga UP! catalog checks.", flush=True)
