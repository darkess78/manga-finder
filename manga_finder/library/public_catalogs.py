import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .archive_matching import GUID, chapter_key, chapter_order
from .catalogs import MANGADEX_API, CatalogAccessChallenge, CatalogClient, mangadex_feed, save
from .planner import WEEB_CENTRAL, observed_number, season_chapter


HOSTS = {
    "MangaDex": frozenset({"mangadex.org", "www.mangadex.org"}),
    "MangaHere": frozenset({"www.mangahere.cc", "mangahere.cc"}),
    "MangaK": frozenset({"mangak.io"}),
    "MangaPill": frozenset({"mangapill.com"}),
    "Weeb Central": frozenset({"weebcentral.com"}),
    "ZazaManga": frozenset({"www.zazamanga.com", "zazamanga.com"}),
}


def exact_links(root, links, reader_path):
    host = urlsplit(root).hostname
    chapters = {}
    for reference, label in links:
        url = urljoin(root, reference)
        address = urlsplit(url)
        if address.scheme == "https" and address.hostname == host and reader_path.fullmatch(address.path):
            chapters[url] = label
    return chapters


def chapter_catalog(client, site, url):
    address = urlsplit(url)
    if site == "ZazaManga" and address.hostname == "zazamanga.com":
        address = address._replace(netloc="www.zazamanga.com")
        url = address.geturl()
    if site == "MangaDex":
        parts = address.path.strip("/").split("/")
        if len(parts) not in (2, 3) or parts[0] not in {"title", "manga"} or not GUID.fullmatch(parts[1]):
            raise ValueError("Expected a MangaDex series URL")
        identity = parts[1]
        catalog = f"{MANGADEX_API}/manga/{identity}/feed"
        chapters = {}
        for row in mangadex_feed(client, identity):
            if row["language"] == "en" and row["pages"] > 0 and not row["external_url"] and GUID.fullmatch(row["id"]):
                number = chapter_key(row["number"])
                label = f"Chapter {number}" if number else "Unnumbered release"
                chapters[f"https://mangadex.org/chapter/{row['id']}"] = label
        return catalog, chapters
    catalog = url
    selector = "a[href]"
    if site == "Weeb Central":
        series = re.fullmatch(r"(/series/[A-Za-z0-9]+)(?:/[^/]+)?/?", address.path)
        if not series:
            raise ValueError("Expected a Weeb Central series URL")
        catalog = urljoin(url, series[1] + "/full-chapter-list")
        reader = re.compile(r"/chapters/[A-Za-z0-9]+")
    elif site == "MangaPill":
        series = re.fullmatch(r"/manga/([0-9]+)/[\w-]+/?", address.path)
        if not series:
            raise ValueError("Expected a MangaPill series URL")
        reader = re.compile(rf"/chapters/{series[1]}-[0-9]+/[\w.-]+/?")
        selector = "#chapters a[href]"
    elif site in {"MangaHere", "ZazaManga"}:
        series_path = address.path.rstrip("/") + "/"
        if not re.fullmatch(r"/manga/[\w-]+/", series_path):
            raise ValueError(f"Expected a {site} series URL")
        suffix = (r"chapter-\d+(?:\.\d+)?/?" if site == "ZazaManga"
                  else r"(?:v(?:\d+|TBD)/)?c\d+(?:\.\d+)?/.*")
        reader = re.compile(re.escape(series_path) + suffix, re.I)
    page = BeautifulSoup(client.get(catalog, html=True), "html.parser")
    if site == "MangaK":
        data = page.find("script", id="__NEXT_DATA__")
        if data is None or data.string is None:
            raise ValueError("Missing MangaK series data")
        manga = json.loads(data.string)["props"]["pageProps"]["initialManga"]
        identity = str(manga["id"])
        if not re.fullmatch(r"[A-Za-z0-9-]+", identity):
            raise ValueError("Invalid MangaK series ID")
        catalog = f"https://api.mangak.io/titles/{identity}/chapters"
        listing = client.get(catalog)["data"]["chapters"]
        reader = re.compile(rf"/titles/{re.escape(identity)}-[^/]+/[^/]+/?")
        links = ((row["url"], row.get("name") or "") for row in listing if isinstance(row.get("url"), str))
    else:
        links = ((tag["href"], tag.get_text(" ", strip=True)) for tag in page.select(selector))
    return catalog, exact_links(url, links, reader)


def probe_catalog(client, case):
    result = {key: case[key] for key in ("site", "wanted_title", "link", "url")}
    site = result["site"]
    address = urlsplit(result["url"])
    if site not in HOSTS:
        return {**result, "outcome": "unsupported_catalog"}
    if address.scheme != "https" or address.hostname not in HOSTS[site]:
        return {**result, "outcome": "invalid_source_url"}
    try:
        source_url, links = chapter_catalog(client, site, result["url"])
    except CatalogAccessChallenge as error:
        return {**result, "outcome": "access_challenge", "error": str(error)}
    except HTTPError as error:
        return {**result, "outcome": "http_error", "http_status": error.code}
    except (URLError, OSError) as error:
        return {**result, "outcome": "connection_error", "error": str(error)}
    except (KeyError, TypeError, ValueError) as error:
        return {**result, "outcome": "unexpected_catalog", "error": str(error)}
    module = WEEB_CENTRAL if site == "Weeb Central" else ""
    numbered = [(chapter_order(number), number, route, label) for route, label in links.items()
                if (number := observed_number(module, route, label))]
    latest = [{"number": number, "route": route, "label": label}
              for _, number, route, label in sorted(numbered, reverse=True)[:8]]
    numbering_needs_review = [
        {"route": route, "label": label, "season": numbering[0], "chapter": numbering[1]}
        for route, label in links.items() if (numbering := season_chapter(label))
    ]
    return {**result, "catalog_url": source_url, "chapter_link_count": len(links),
            "latest_displayed_chapters": latest,
            "numbering_needs_review": numbering_needs_review,
            "reader_links": [{"route": route, "label": label} for route, label in links.items()],
            "outcome": "catalog_links_found" if links else "no_exact_reader_links"}


def check_catalogs(cases, output):
    client = CatalogClient(0.65, headers={"User-Agent": "Mozilla/5.0"})
    results = [probe_catalog(client, case) for case in cases]
    save(output, results)
    return len(results)
