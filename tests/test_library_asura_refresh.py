import json
from datetime import datetime, timedelta, timezone

from manga_finder.library import catalogs


def test_asura_refresh_only_reuses_recent_unchanged_chapter_lists(tmp_path, monkeypatch):
    checked_at = datetime.now(timezone.utc)
    index = [
        {
            "slug": slug, "title": slug, "chapter_count": 1,
            "updated_at": "2026-12-11T17:00:00+00:00",
            "latest_chapters": [{"id": 1, "number": 1, "is_premium": False, "view_count": 100}],
        }
        for slug in ("unchanged", "unlocked", "stale", "new")
    ]
    unchanged, unlocked, stale, _ = index
    old_unlocked = {
        **unlocked,
        "latest_chapters": [{**unlocked["latest_chapters"][0], "is_premium": True}],
    }
    retained = {"number": 1, "url": "unchanged/chapters/1", "premium": False}
    snapshot = tmp_path / "asura.json"
    snapshot.write_text(json.dumps({"series": [
        {
            "slug": row["slug"],
            "index_revision": catalogs.asura_revision(row),
            "chapters_checked_at": (checked_at - age).isoformat(),
            "chapters": [retained],
        }
        for row, age in (
            ({**unchanged, "latest_chapters": [{**unchanged["latest_chapters"][0], "view_count": 1}]},
             timedelta(hours=1)),
            (old_unlocked, timedelta(hours=1)),
            (stale, timedelta(hours=13)),
        )
    ]}), encoding="utf-8")
    fetched = []

    class Client:
        def get(self, url, params=None):
            if url == catalogs.ASURA_API:
                return {"data": index, "meta": {"total": len(index), "has_more": False}}
            slug = url.split("/")[-2]
            fetched.append(slug)
            return {"data": [{"number": 1, "is_premium": False, "page_count": 20}]}

    monkeypatch.setattr(catalogs, "CatalogClient", lambda spacing: Client())
    catalogs.fetch_asura(snapshot, previous=snapshot)

    result = json.loads(snapshot.read_text(encoding="utf-8"))
    by_slug = {row["slug"]: row for row in result["series"]}
    assert fetched == ["unlocked", "stale", "new"]
    assert result["errors"] == []
    assert result["reused_chapter_lists"] == 1
    assert by_slug["unchanged"]["chapters"] == [retained]
    assert by_slug["unchanged"]["chapters_checked_at"] == (checked_at - timedelta(hours=1)).isoformat()
    assert by_slug["unlocked"]["chapters"][0]["premium"] is False
    assert by_slug["new"]["chapters"][0]["url"] == "new/chapters/1"
