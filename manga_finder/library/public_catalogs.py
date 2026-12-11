import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .archive_matching import chapter_order
from .catalogs import CatalogClient, save
from .planner import observed_number, season_chapter


HOSTS = {
    "MangaHere": frozenset({"www.mangahere.cc", "mangahere.cc"}),
    "MangaK": frozenset({"mangak.io"}),
    "Weeb Central": frozenset({"weebcentral.com"}),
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
    if site == "Weeb Central":
        series = re.fullmatch(r"(/series/[A-Za-z0-9]+)(?:/[^/]+)?/?", address.path)
        if not series:
            raise ValueError("Expected a Weeb Central series URL")
        catalog = urljoin(url, series[1] + "/full-chapter-list")
        reader = re.compile(r"/chapters/[A-Za-z0-9]+")
    else:
        catalog = url
        series_path = address.path.rstrip("/") + "/"
        if site == "MangaHere" and not re.fullmatch(r"/manga/[\w-]+/", series_path):
            raise ValueError("Expected a MangaHere series URL")
        reader = re.compile(re.escape(series_path) + r"(?:v(?:\d+|TBD)/)?c\d+(?:\.\d+)?/.*", re.I)
    page = BeautifulSoup(client.get(catalog, html=True), "html.parser")
    if site == "MangaK":
        data = page.find("script", id="__NEXT_DATA__")
        manga = json.loads(data.get_text() if data else "{}")["props"]["pageProps"]["initialManga"]
        identity = str(manga["id"])
        if not re.fullmatch(r"[A-Za-z0-9-]+", identity):
            raise ValueError("Invalid MangaK series ID")
        catalog = f"https://api.mangak.io/titles/{identity}/chapters"
        listing = client.get(catalog)["data"]["chapters"]
        reader = re.compile(rf"/titles/{re.escape(identity)}-[^/]+/[^/]+/?")
        links = ((row["url"], row.get("name") or "") for row in listing if isinstance(row.get("url"), str))
    else:
        links = ((tag["href"], tag.get_text(" ", strip=True)) for tag in page.select("a[href]"))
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
    except HTTPError as error:
        return {**result, "outcome": "http_error", "http_status": error.code}
    except (URLError, OSError) as error:
        return {**result, "outcome": "connection_error", "error": str(error)}
    except (KeyError, TypeError, ValueError) as error:
        return {**result, "outcome": "unexpected_catalog", "error": str(error)}
    numbered = [(chapter_order(number), number, route, label) for route, label in links.items()
                if (number := observed_number("", route, label))]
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
