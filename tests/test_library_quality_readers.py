from urllib.error import HTTPError

import pytest

from manga_finder.library import quality


class ReaderClient:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, *, html):
        assert html
        self.calls.append(url)
        result = self.pages[url]
        if isinstance(result, Exception):
            raise result
        return result


def test_mangak_rejects_a_different_chapter_from_the_reader():
    url = "https://mangak.io/titles/book1-title/id-chapter-2"
    client = ReaderClient({url: """
        <script id="__NEXT_DATA__" type="application/json">
          {"props":{"pageProps":{"initialManga":{"id":"book1"},
          "initialChapter":{"url":"/titles/book1-title/different-chapter-3"}}}}
        </script>
    """})
    with pytest.raises(ValueError, match="different chapter or series"):
        quality.reader_images(client, "MangaK", url)


def test_weeb_reader_samples_report_their_order_and_digest(monkeypatch):
    url = "https://weebcentral.com/chapters/CHAPTER1"
    fragment = url + "/images?reading_style=long_strip"
    client = ReaderClient({fragment: """
        <img src="https://example.com/cover.png" alt="Cover">
        <img src="https://example.com/1.png" alt="Page 1">
        <img src="https://example.com/2.png" alt="Page 2">
        <img src="https://example.com/3.png" alt="Page 3">
        <img src="https://example.com/4.png" alt="Page 4">
    """})

    def sample(src, referer):
        assert referer == url
        return {"width": 1200, "sha256": src.rsplit("/", 1)[-1]}

    monkeypatch.setattr(quality, "sample_image", sample)
    result = quality.probe_readers(client, {"readers": {"Weeb Central": url}}, set())
    report = result["Weeb Central"]
    assert report["page_count"] == 4
    assert [(p["page"], p["sha256"]) for p in report["pages"]] == [(1, "1.png"), (3, "3.png"), (4, "4.png")]


def test_zazamanga_media_uses_the_public_site_root_as_referer(monkeypatch):
    url = "https://www.zazamanga.com/manga/example/chapter-3"
    client = ReaderClient({url: """
        <img class="wp-manga-chapter-img" id="manga-image-0" src="https://img.example.com/example/3/0.webp">
        <img class="wp-manga-chapter-img" id="manga-image-1" src="https://img.example.com/example/3/1.webp">
    """})

    def sample(src, referer):
        assert referer == "https://www.zazamanga.com/"
        return {"width": 1080}

    monkeypatch.setattr(quality, "sample_image", sample)
    result = quality.probe_readers(client, {"readers": {"ZazaManga": url}}, set())
    assert result["ZazaManga"]["page_count"] == 2


def test_a_rate_limited_reader_is_skipped_for_the_rest_of_the_batch():
    first = "https://mangapill.com/chapters/8278-10001000/title-chapter-1"
    second = "https://mangapill.com/chapters/8278-10002000/title-chapter-2"
    client = ReaderClient({first: HTTPError(first, 429, "Too Many Requests", {}, None)})
    limited = set()
    result = quality.probe_readers(client, {"readers": {"MangaPill": first}}, limited)
    assert result["MangaPill"]["http_status"] == 429
    result = quality.probe_readers(client, {"readers": {"MangaPill": second}}, limited)
    assert "rate-limited" in result["MangaPill"]["error"]
    assert client.calls == [first]
