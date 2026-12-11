import json
import os
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ASURA_API = "https://api.asurascans.com/api/series"
MANGADEX_API = "https://api.mangadex.org"
HEADERS = {"User-Agent": "Personal manga library coverage check", "Accept": "application/json"}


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


def fetch_asura(out):
    client = CatalogClient(0.55)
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
    for index, (slug, result) in enumerate(listings.items(), start=1):
        try:
            remote = client.get(f"{ASURA_API}/{slug}/chapters")["data"]
            chapters = [
                {"number": ch["number"], "title": ch.get("title"), "pages": ch.get("page_count"),
                 "premium": ch.get("is_premium"), "url": f"{slug}/chapters/{ch['number']}"}
                for ch in remote
            ]
            rows.append({
                "slug": slug, "title": result["title"], "author": result.get("author"),
                "artist": result.get("artist"), "type": result.get("type"),
                "site_url": result.get("public_url"), "cover": result.get("cover"),
                "listed_chapters": result.get("chapter_count"), "chapters": chapters,
            })
        except (OSError, ValueError, KeyError) as error:
            errors.append({"slug": slug, "reason": type(error).__name__,
                           "code": getattr(error, "code", None)})
        if index % 25 == 0:
            print(f"Asura chapter lists checked {index}/{len(listings)}.", flush=True)
    save(out, {"checked_at": datetime.now(timezone.utc).isoformat(), "series": rows, "errors": errors})
    print(f"Saved {len(rows)} Asura chapter lists. Requests that failed: {len(errors)}.", flush=True)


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
                    break
            rows[series_id] = chapters
        except (OSError, ValueError, KeyError) as error:
            errors.append({"id": series_id, "reason": type(error).__name__,
                           "code": getattr(error, "code", None)})
        if index % 20 == 0:
            print(f"MangaDex series checked {index}/{len(ids)}.", flush=True)
            save(out, {"checked_at": datetime.now(timezone.utc).isoformat(),
                       "series": rows, "errors": errors})
    save(out, {"checked_at": datetime.now(timezone.utc).isoformat(), "series": rows, "errors": errors})
    print(f"Saved {len(rows)} public MangaDex chapter lists. Requests that failed: {len(errors)}.", flush=True)
