import json
from collections import Counter

from ..matching import exact_title_key as title_key


FILES = {
    "MangaHere": "FanFox.lua", "FanFox": "FanFox.lua",
    "MangaK": "MangaK.lua", "Weeb Central": "WeebCentral.lua", "MangaGo": "MangaGo.lua",
    "MangaFire": "MangaFire.lua", "MangaDotNet": "MangaDotNet.lua", "MangaKatana": "MangaKatana.lua",
    "MangaHub": "MangaHubIO.lua", "MangaNato": "MangaNato.lua", "MangaKakalot": "MangaKakalot.lua",
    "WEBTOON": "WebToons.lua", "LHTranslation": "LHTranslation.lua", "GDScans": "GDScans.lua",
    "FlameComics": "FlameComics.lua", "Comix": "Comix.lua", "MangaPark": "MangaPark.lua",
    "OniSaga": "OniSaga.lua", "MangaBall": "MangaBall.lua", "KaliScanIo": "KaliScan.lua",
}
SOURCE_NAMES = {"Mangahere": "MangaHere", "MangaFox": "FanFox", "Webtoons.com": "WEBTOON",
                "Manganato": "MangaNato", "Mangakakalot": "MangaKakalot"}
PREFER = {site: i for i, site in enumerate(
    ("WEBTOON", "MangaHere", "FanFox", "MangaFire", "MangaDotNet", "Weeb Central",
     "MangaKatana", "MangaK", "MangaNato", "MangaKakalot", "MangaGo", "MangaHub")
)}


def select(matches, library, per_site, per_title, previous=(), gap_priority=None):
    gap_priority = gap_priority or {}
    priority = {}
    for item in library:
        key = title_key(item["title"])
        gap = item["counts"].get("needs_source_or_chapter_review", 0)
        queued = item["counts"].get("paused_candidates", 0)
        score = (
            item["source"] == "Webtoons.com", item["source"] == "Asura Scans",
            gap_priority.get(key, 0), gap, queued,
        )
        if key not in priority or score > priority[key][0]:
            priority[key] = (score, item)
    cases = {}
    checked = {(case["module"], case["link"].casefold()) for case in previous}
    counts = Counter()
    for key, (_, entry) in sorted(priority.items(), key=lambda pair: pair[1][0], reverse=True):
        if key not in matches:
            continue
        original = SOURCE_NAMES.get(entry["source"], entry["source"])
        picked = 0
        per_title_sites = set()
        rows = sorted(matches[key], key=lambda row: (
            row["author_match"] is not True, row["matched_via"] != "title",
            PREFER.get(row["site"], len(PREFER)),
        ))
        for row in rows:
            site = row["site"]
            identity = (row["module"], row["link"].casefold())
            if (site not in FILES or site in per_title_sites or row["author_match"] is False
                    or counts[site] >= per_site or identity in cases or identity in checked):
                continue
            if site == original and site != "WEBTOON" and not entry["counts"].get("needs_source_or_chapter_review"):
                continue
            cases[identity] = dict(row, file=FILES[site], wanted_key=key, wanted_title=entry["title"])
            counts[site] += 1
            per_title_sites.add(site)
            picked += 1
            if picked == per_title:
                break
    print("Queued catalog checks by site:", dict(counts))
    print("Titles with at least one live candidate:", len({row["wanted_key"] for row in cases.values()}))
    return list(cases.values())
