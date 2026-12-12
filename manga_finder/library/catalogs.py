import json
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


ASURA_API = "https://api.asurascans.com/api/series"
MANGADEX_API = "https://api.mangadex.org"
HEADERS = {"User-Agent": "Personal manga library coverage check", "Accept": "application/json"}
ASURA_CHAPTER_CACHE_MAX_AGE = timedelta(hours=12)


class CatalogAccessChallenge(ValueError):
    pass


class CatalogClient:
    def __init__(self, spacing, *, headers=None):
        self.spacing = spacing
        self.headers = {**HEADERS, **(headers or {})}
        self.last_call = 0

    def get(self, url, params=None, *, html=False):
        if params:
            url += "?" + urlencode(params, doseq=True)
        headers = {**self.headers, "Accept": "text/html"} if html else self.headers
        for attempt in range(3):
            time.sleep(max(0, self.last_call + self.spacing - time.monotonic()))
            self.last_call = time.monotonic()
            try:
                with urlopen(Request(url, headers=headers), timeout=18) as response:
                    if urlsplit(response.geturl()).path.rstrip("/") == "/edge/challenge":
                        raise CatalogAccessChallenge("The provider returned an access challenge")
                    return response.read() if html else json.load(response)
            except HTTPError as error:
                if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise
                delay = error.headers.get("Retry-After", "")
                time.sleep(min(int(delay), 120) if delay.isdecimal() else 2 ** attempt)
            except (OSError, URLError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError("Unreachable")


def save(path, items):
    staged = path.with_suffix(".next")
    staged.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    os.replace(staged, path)


def asura_revision(series):
    latest = series.get("latest_chapters")
    if not series.get("updated_at") or not isinstance(latest, list):
        return None
    chapter_fields = ("id", "number", "title", "page_count", "is_premium", "early_access_until", "published_at")
    return {
        "updated_at": series["updated_at"],
        "last_chapter_at": series.get("last_chapter_at"),
        "chapter_count": series.get("chapter_count"),
        "latest": [{field: chapter.get(field) for field in chapter_fields} for chapter in latest],
    }


def recent_asura_chapters(previous, revision, now):
    if not previous or revision is None or previous.get("index_revision") != revision:
        return False
    if not isinstance(previous.get("chapters"), list):
        return False
    try:
        checked = datetime.fromisoformat(previous["chapters_checked_at"])
        age = now - checked
    except (KeyError, TypeError, ValueError):
        return False
    return timedelta() <= age < ASURA_CHAPTER_CACHE_MAX_AGE


def fetch_asura(out, previous=None):
    client = CatalogClient(0.55)
    previous_rows = {}
    if previous is not None:
        snapshot = json.loads(previous.read_text(encoding="utf-8-sig"))
        previous_rows = {row["slug"]: row for row in snapshot["series"]}
    listings = {}
    offset = 0
    while True:
        response = client.get(ASURA_API, dict(sort="newest", order="desc", limit=20, offset=offset))
        for row in response["data"]:
            listings[row["slug"]] = row
        offset += len(response["data"])
        meta = response["meta"]
        if meta.get("has_more") is False or offset >= meta["total"]:
            break
        if not response["data"]:
            raise ValueError("Asura pagination returned an empty intermediate result")
    print(f"Asura initially listed {len(listings)} series.", flush=True)
    rows = []
    errors = []
    reused = 0
    for index, (slug, result) in enumerate(listings.items(), start=1):
        try:
            revision = asura_revision(result)
            previous_row = previous_rows.get(slug)
            if recent_asura_chapters(previous_row, revision, datetime.now(timezone.utc)):
                chapters = previous_row["chapters"]
                checked = previous_row["chapters_checked_at"]
                reused += 1
            else:
                remote = client.get(f"{ASURA_API}/{slug}/chapters")["data"]
                chapters = [
                    {"number": ch["number"], "title": ch.get("title"), "pages": ch.get("page_count"),
                     "premium": ch.get("is_premium"), "url": f"{slug}/chapters/{ch['number']}"}
                    for ch in remote
                ]
                checked = datetime.now(timezone.utc).isoformat()
            rows.append({
                "slug": slug, "title": result["title"], "author": result.get("author"),
                "artist": result.get("artist"), "type": result.get("type"),
                "site_url": result.get("public_url"), "cover": result.get("cover"),
                "listed_chapters": result.get("chapter_count"), "chapters": chapters,
                "index_revision": revision, "chapters_checked_at": checked,
            })
        except (OSError, ValueError, KeyError) as error:
            errors.append({"slug": slug, "reason": type(error).__name__,
                           "code": getattr(error, "code", None)})
        if index % 25 == 0:
            print(f"Asura titles processed {index}/{len(listings)}.", flush=True)
    save(out, {"checked_at": datetime.now(timezone.utc).isoformat(), "series": rows, "errors": errors,
               "reused_chapter_lists": reused})
    print(f"Saved {len(rows)} Asura chapter lists, including {reused} unchanged lists. "
          f"Requests that failed: {len(errors)}.", flush=True)


def mangadex_feed(client, series_id):
    chapters = []
    offset = 0
    while True:
        result = client.get(
            f"{MANGADEX_API}/manga/{series_id}/feed",
            {"translatedLanguage[]": ["en"], "limit": 500, "offset": offset,
             "order[chapter]": "asc", "includes[]": ["scanlation_group"],
             "includeFutureUpdates": "0"},
        )
        for row in result["data"]:
            data = row["attributes"]
            chapters.append({
                "id": row["id"], "number": data["chapter"], "title": data["title"],
                "pages": data["pages"], "external_url": data["externalUrl"],
                "language": data["translatedLanguage"],
                "groups": [r.get("attributes", {}).get("name") for r in row["relationships"]
                           if r["type"] == "scanlation_group"],
            })
        offset += len(result["data"])
        if offset >= result["total"] or not result["data"]:
            return chapters


def fetch_mangadex(out, ids):
    client = CatalogClient(0.48)
    rows, errors = {}, []
    original = out if out.is_file() else None
    if original:
        data = json.loads(original.read_text(encoding="utf-8"))
        rows.update(data["series"])
    for index, series_id in enumerate(dict.fromkeys(ids), start=1):
        if series_id in rows:
            continue
        try:
            rows[series_id] = mangadex_feed(client, series_id)
        except (OSError, ValueError, KeyError) as error:
            errors.append({"id": series_id, "reason": type(error).__name__,
                           "code": getattr(error, "code", None)})
        if index % 20 == 0:
            print(f"MangaDex series checked {index}/{len(ids)}.", flush=True)
            save(out, {"checked_at": datetime.now(timezone.utc).isoformat(),
                       "series": rows, "errors": errors})
    save(out, {"checked_at": datetime.now(timezone.utc).isoformat(), "series": rows, "errors": errors})
    print(f"Saved {len(rows)} public MangaDex chapter lists. Requests that failed: {len(errors)}.", flush=True)
