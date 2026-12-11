from datetime import datetime, timezone

from .catalogs import ASURA_API, MANGADEX_API, CatalogClient, save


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
