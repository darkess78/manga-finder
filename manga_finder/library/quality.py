import io
import json
import re
from hashlib import sha256
from statistics import median
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

from .catalogs import ASURA_API, MANGADEX_API, CatalogClient
from .public_catalogs import HOSTS


READER_PATHS = {
    "MangaK": re.compile(r"/titles/[^/]+/[^/]+/?"),
    "MangaPill": re.compile(r"/chapters/([0-9]+)-([0-9]+)/[\w.-]+/?"),
    "Weeb Central": re.compile(r"/chapters/[A-Za-z0-9]+/?"),
    "ZazaManga": re.compile(r"/manga/([\w-]+)/chapter-(\d+(?:\.\d+)?)/?"),
}


def sample_image(url, referer):
    from PIL import Image
    if urlsplit(url).scheme != "https":
        raise ValueError("Sample image URL is not HTTPS")
    request = Request(url, headers={"User-Agent": "Personal manga library image comparison",
                                    "Referer": referer})
    ceiling = 12 * 1024**2
    with urlopen(request, timeout=15) as response:
        data = response.read(ceiling + 1)
    if len(data) > ceiling:
        raise ValueError("Sample image exceeds the comparison size limit")
    with Image.open(io.BytesIO(data)) as image:
        pixels = list(image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).getdata())
        fingerprint = 0
        for row in range(8):
            for column in range(8):
                offset = row * 9 + column
                fingerprint = (fingerprint << 1) | (pixels[offset] > pixels[offset + 1])
        return {"width": image.width, "height": image.height, "format": image.format, "sha256": sha256(data).hexdigest(),
                "encoded_bytes": len(data), "visual_fingerprint": f"{fingerprint:016x}"}


def representative_pages(urls, referer, *, include_quartiles=False):
    if not urls:
        raise ValueError("The reader returned no images")
    indexes = {0, len(urls) // 2, len(urls) - 1}
    if include_quartiles and len(urls) >= 5:
        indexes.update({len(urls) // 4, 3 * len(urls) // 4})
    samples = [{"page": index + 1, **sample_image(urls[index], referer)} for index in sorted(indexes)]
    return {"page_count": len(urls), "sample_count": len(samples),
            "median_sampled_width": median(item["width"] for item in samples), "pages": samples}


def higher_resolution(result, sites=("Asura Scans", "MangaDex")):
    if len(sites) != 2:
        return None
    left_site, right_site = sites
    left, right = result.get(left_site, {}), result.get(right_site, {})
    if not left.get("pages") or not right.get("pages"):
        return None
    if left["page_count"] != right["page_count"] or len(left["pages"]) != len(right["pages"]):
        return None
    distances = [
        (int(a["visual_fingerprint"], 16) ^ int(b["visual_fingerprint"], 16)).bit_count()
        for a, b in zip(left["pages"], right["pages"])
    ]
    if len(distances) < 2 or max(distances) > 8:
        return None
    widths = left["median_sampled_width"], right["median_sampled_width"]
    if max(widths) < 1.15 * min(widths):
        return None
    return left_site if widths[0] > widths[1] else right_site


def reader_images(client, site, url):
    address = urlsplit(url)
    if (site not in READER_PATHS or address.scheme != "https" or address.hostname not in HOSTS[site]
            or address.username or address.password or address.port or address.query or address.fragment):
        raise ValueError("Expected a public chapter URL from a supported reader")
    route = READER_PATHS[site].fullmatch(address.path)
    if route is None:
        raise ValueError("The URL does not select an exact chapter")
    reader = url.rstrip("/") + "/images?reading_style=long_strip" if site == "Weeb Central" else url
    page = BeautifulSoup(client.get(reader, html=True), "html.parser")
    if site == "MangaK":
        data = page.find("script", id="__NEXT_DATA__")
        if data is None or data.string is None:
            raise ValueError("Missing MangaK reader data")
        props = json.loads(data.string)["props"]["pageProps"]
        chapter = props["initialChapter"]
        title_id = str(props["initialManga"]["id"])
        if (chapter["url"].rstrip("/") != address.path.rstrip("/")
                or not address.path.split("/")[2].startswith(title_id + "-")):
            raise ValueError("MangaK returned a different chapter or series")
        urls = chapter["images"]
        if [item["url"] for item in chapter["pages"]] != urls:
            raise ValueError("MangaK returned inconsistent image lists")
        return urls
    if site == "MangaPill":
        urls = [tag["data-src"] for tag in page.select("img.js-page[data-src]")]
        if any(f"/{route[1]}/{route[2]}/" not in urlsplit(image).path for image in urls):
            raise ValueError("MangaPill returned images from a different chapter")
        return urls
    if site == "Weeb Central":
        return [tag["src"] for tag in page.select('img[alt^="Page "][src]')]
    urls = []
    for index, tag in enumerate(page.select("img.wp-manga-chapter-img[src]")):
        image = tag["src"]
        if (tag.get("id") != f"manga-image-{index}"
                or urlsplit(image).path != f"/{route[1]}/{route[2]}/{index}.webp"):
            raise ValueError("ZazaManga returned an incorrect page identity or sequence")
        urls.append(image)
    return urls


def probe_readers(client, item, rate_limited):
    result = dict(item)
    sites = tuple(item["readers"])
    for site, url in item["readers"].items():
        if site in rate_limited:
            result[site] = {"error": "The provider rate-limited this batch"}
            continue
        try:
            urls = reader_images(client, site, url)
            if len(set(urls)) != len(urls):
                raise ValueError("The reader listed duplicate image URLs")
            referer = "https://www.zazamanga.com/" if site == "ZazaManga" else url
            result[site] = representative_pages(urls, referer, include_quartiles=True)
        except HTTPError as error:
            if error.code == 429:
                rate_limited.add(site)
            result[site] = {"http_status": error.code, "error": str(error)}
        except (OSError, KeyError, TypeError, ValueError) as error:
            result[site] = {"error": str(error)}
    result["higher_resolution_source"] = higher_resolution(result, sites)
    return result


def compare_samples(plan, output):
    client = CatalogClient(0.7)
    readers = CatalogClient(0.7, headers={"User-Agent": "Mozilla/5.0"})
    results = []
    rate_limited = set()
    for item in plan:
        if "readers" in item:
            results.append(probe_readers(readers, item, rate_limited))
            continue
        result = dict(item)
        try:
            response = client.get(f"{ASURA_API}/{item['asura_slug']}/chapters/{item['number']}")["data"]
            asura = response.get("chapter", response)
            dex = client.get(f"{MANGADEX_API}/at-home/server/{item['mangadex_chapter_id']}")
        except (OSError, KeyError, ValueError) as error:
            result["error"] = type(error).__name__
            results.append(result)
            continue
        if asura.get("is_premium") or not asura.get("pages") or not dex["chapter"]["data"]:
            result["note"] = "At least one source had no public page list for the sample"
        else:
            chapter = dex["chapter"]
            urls = [f"{dex['baseUrl']}/data/{chapter['hash']}/{quote(name)}" for name in chapter["data"]]
            for site, page_urls, origin in (
                ("Asura Scans", [page["url"] for page in asura["pages"]], "https://asurascans.com/"),
                ("MangaDex", urls, "https://mangadex.org/"),
            ):
                try:
                    result[site] = representative_pages(page_urls, origin)
                except (OSError, ValueError) as error:
                    result[site] = {"error": type(error).__name__}
        result["higher_resolution_source"] = higher_resolution(result)
        results.append(result)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Finished {len(results)} same-chapter image sample comparisons.")
