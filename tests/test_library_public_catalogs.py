import io

from manga_finder.library import catalogs
from manga_finder.library.public_catalogs import probe_catalog


class StubClient:
    def __init__(self, responses):
        self.responses = responses
        self.requests = []

    def get(self, url, params=None, *, html=False):
        self.requests.append((url, html))
        if params is not None:
            assert params["translatedLanguage[]"] == ["en"]
            return self.responses[url, params["offset"]]
        return self.responses[url]


def candidate(site, url):
    return {"site": site, "url": url, "link": "/", "wanted_title": "Example Series"}


def test_mangahere_ignores_recommendations_and_orders_rendered_chapter_numbers():
    url = "https://www.mangahere.cc/manga/example/"
    client = StubClient({
        url: """
            <a href="/manga/example/c098/1.html">Chapter 98</a>
            <a href="/manga/example/v10/c101.5/1.html">Chapter 101.5</a>
            <a href="/manga/example/c101.10/1.html">Chapter 101.10</a>
            <a href="/manga/other/c203/1.html">Chapter 203</a>
            <a href="https://other.example/manga/example/c999/1.html">Chapter 999</a>
        """,
    })
    result = probe_catalog(client, candidate("MangaHere", url))
    assert result["chapter_link_count"] == 3
    assert [row["number"] for row in result["latest_displayed_chapters"]] == ["101.10", "101.5", "98"]


def test_mangapill_uses_the_chapter_list_and_the_exact_series_id():
    url = "https://mangapill.com/manga/8278/example"
    client = StubClient({
        url: """
            <a href="/chapters/8278-10112000/example-chapter-112">Chapter 112</a>
            <div id="chapters">
                <a href="/chapters/8278-10109000/example-chapter-109">Chapter 109</a>
                <a href="/chapters/8278-10000500/example-chapter-0-5">Chapter 0.5</a>
                <a href="/chapters/82780-10200000/other-chapter-200">Chapter 200</a>
            </div>
        """,
    })
    result = probe_catalog(client, candidate("MangaPill", url))
    assert result["chapter_link_count"] == 2
    assert [row["number"] for row in result["latest_displayed_chapters"]] == ["109", "0.5"]


def test_zazamanga_uses_the_exact_series_slug_on_the_canonical_domain():
    url = "https://zazamanga.com/manga/example"
    canonical = "https://www.zazamanga.com/manga/example"
    client = StubClient({
        canonical: """
            <a href="/manga/example/chapter-414">Chapter 414</a>
            <a href="/manga/example/chapter-413.5">Chapter 413.5</a>
            <a href="/manga/example-sequel/chapter-415">Chapter 415</a>
            <a href="https://elsewhere.example/manga/example/chapter-416">Chapter 416</a>
        """,
    })
    result = probe_catalog(client, candidate("ZazaManga", url))
    assert client.requests == [(canonical, True)]
    assert result["chapter_link_count"] == 2
    assert [row["number"] for row in result["latest_displayed_chapters"]] == ["414", "413.5"]


def test_weeb_central_uses_the_series_chapter_fragment():
    url = "https://weebcentral.com/series/ABC123/Example-Series"
    fragment = "https://weebcentral.com/series/ABC123/full-chapter-list"
    client = StubClient({
        fragment: """
            <a href="/chapters/DEFG2"><span>Episode 12</span></a>
            <a href="/chapters/DEFG1">Episode 11</a>
            <a href="/series/ABC123/Example-Series">Episode 101</a>
        """,
    })
    result = probe_catalog(client, candidate("Weeb Central", url))
    assert client.requests == [(fragment, True)]
    assert result["chapter_link_count"] == 2
    assert result["latest_displayed_chapters"][0]["number"] == "12"


def test_weeb_central_reports_season_local_numbers_for_review():
    url = "https://weebcentral.com/series/GOSU/Gosu"
    fragment = "https://weebcentral.com/series/GOSU/full-chapter-list"
    client = StubClient({
        fragment: """
            <a href="/chapters/SEASON2">S2 - Chapter 1</a>
            <a href="/chapters/SEASON1">S1 - Chapter 1</a>
        """,
    })
    result = probe_catalog(client, candidate("Weeb Central", url))

    assert result["chapter_link_count"] == 2
    assert result["latest_displayed_chapters"] == []
    assert result["numbering_needs_review"] == [
        {"route": "https://weebcentral.com/chapters/SEASON2", "label": "S2 - Chapter 1",
         "season": 2, "chapter": "1"},
        {"route": "https://weebcentral.com/chapters/SEASON1", "label": "S1 - Chapter 1",
         "season": 1, "chapter": "1"},
    ]


def test_weeb_central_reports_hash_and_hunt_chapter_numbers():
    url = "https://weebcentral.com/series/ABC123/Example-Series"
    fragment = "https://weebcentral.com/series/ABC123/full-chapter-list"
    client = StubClient({
        fragment: """
            <a href="/chapters/FIRST"># 145 Last Read 2024-09-07T17:04:15.717343Z</a>
            <a href="/chapters/SECOND">Hunt 109</a>
            <a href="/chapters/THIRD">Unknown phrase 999</a>
        """,
    })
    result = probe_catalog(client, candidate("Weeb Central", url))
    assert result["chapter_link_count"] == 3
    assert [row["number"] for row in result["latest_displayed_chapters"]] == ["145", "109"]


def test_mangadex_reads_the_exact_paginated_english_feed():
    manga_id = "c7edcab0-9029-4e59-88bd-26f66543fe75"
    chapter_id = "1a44d64e-510c-4fa7-bea6-45f7ded34673"
    url = f"https://mangadex.org/title/{manga_id}/example-series"
    endpoint = f"https://api.mangadex.org/manga/{manga_id}/feed"

    def release(chapter, pages, external=None, language="en"):
        return {"id": chapter_id, "relationships": [], "attributes": {
            "chapter": chapter, "title": "", "pages": pages,
            "translatedLanguage": language, "externalUrl": external,
        }}

    client = StubClient({
        (endpoint, 0): {"data": [release("12", 0), release("14", 8, "https://publisher.example")], "total": 4},
        (endpoint, 2): {"data": [release("17", 20, language="jp"), release("13.5", 23)], "total": 4},
    })
    result = probe_catalog(client, candidate("MangaDex", url))
    assert client.requests == [(endpoint, False), (endpoint, False)]
    assert result["chapter_link_count"] == 1
    assert result["latest_displayed_chapters"] == [
        {"number": "13.5", "route": f"https://mangadex.org/chapter/{chapter_id}", "label": "Chapter 13.5"},
    ]


def test_mangadex_reports_an_access_challenge(monkeypatch):
    def fetch(*args, **kwargs):
        response = io.BytesIO(b"<!doctype html><title>Access challenge</title>")
        response.geturl = lambda: "https://mangadex.org/edge/challenge?src=example"
        return response

    monkeypatch.setattr(catalogs, "urlopen", fetch)
    result = probe_catalog(
        catalogs.CatalogClient(0),
        candidate("MangaDex", "https://mangadex.org/title/c7edcab0-9029-4e59-88bd-26f66543fe75"),
    )
    assert result["outcome"] == "access_challenge"


def test_mangak_uses_catalog_id_and_chapter_labels_from_the_public_api():
    url = "https://mangak.io/example-series"
    endpoint = "https://api.mangak.io/titles/series-1/chapters"
    client = StubClient({
        url: """
            <script id="__NEXT_DATA__" type="application/json">
            {"props":{"pageProps":{"initialManga":{"id":"series-1"}}}}
            </script>
        """,
        endpoint: {"data": {"chapters": [
            {"url": "/titles/series-1-example/a-chapter-110", "name": "Chapter 110"},
            {"url": "/titles/series-2-other/z-chapter-999", "name": "Chapter 999"},
            {"url": "/titles/series-1-example/b-chapter-99", "name": "Chapter 99"},
        ]}},
    })
    result = probe_catalog(client, candidate("MangaK", url))
    assert client.requests == [(url, True), (endpoint, False)]
    assert result["chapter_link_count"] == 2
    assert result["latest_displayed_chapters"][0]["number"] == "110"


def test_catalog_source_urls_are_checked_before_opening_links():
    client = StubClient({})
    result = probe_catalog(client, candidate("Weeb Central", "https://other.example/series/ABC123/Example-Series"))
    assert result["outcome"] == "invalid_source_url"
    assert not client.requests
