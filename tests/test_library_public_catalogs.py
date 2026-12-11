from manga_finder.library.public_catalogs import probe_catalog


class StubClient:
    def __init__(self, responses):
        self.responses = responses
        self.requests = []

    def get(self, url, *, html=False):
        self.requests.append((url, html))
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
