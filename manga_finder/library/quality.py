import io
import json
from statistics import median
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from .catalogs import ASURA_API, MANGADEX_API, CatalogClient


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
        return {"width": image.width, "height": image.height, "format": image.format,
                "encoded_bytes": len(data), "visual_fingerprint": f"{fingerprint:016x}"}


def representative_pages(urls, referer):
    indexes = sorted({0, len(urls) // 2, len(urls) - 1})
    samples = [sample_image(urls[index], referer) for index in indexes]
    return {"page_count": len(urls), "sample_count": len(samples),
            "median_sampled_width": median(item["width"] for item in samples), "pages": samples}


def higher_resolution(result):
    left, right = result.get("Asura Scans", {}), result.get("MangaDex", {})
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
    return "Asura Scans" if widths[0] > widths[1] else "MangaDex"


def compare_samples(plan, output):
    client = CatalogClient(0.7)
    results = []
    for item in plan:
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
