import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


from ..matching import author_key, exact_title_key as key, verified_title_keys
MODULES = {
    "d07c9c2425764da8ba056505f57cf40c": ("MangaDex", "https://mangadex.org"),
    "7103ae6839ea46ec80cdfc2c4b37c803": ("Asura Scans", "https://asurascans.com"),
    "85451defbfe64c5a942990c72ed86fed": ("MangaK", "https://mangak.io"),
    "8e7bd7b38aa041aa9bc1bddeec33b6f4": ("MangaHere", "https://www.mangahere.cc"),
    "0d3653a8d9b747a381374f32e0a1641e": ("FanFox", "https://fanfox.net"),
    "abbde9b6468f45939e5603416d73ac47": ("Weeb Central", "https://weebcentral.com"),
    "77c3c3cd38444bd7bb4e5f63f2c5c93c": ("MangaGo", "https://www.mangago.me"),
    "23eb3a472201427e8824ecdd5223bad7": ("MangaFire", "https://mangafire.to"),
    "64b2532a580f4ebd89850bdb2a567478": ("MangaDotNet", "https://mangadot.net"),
    "29826228ef9e4d1bad17f4c22e8d9951": ("MangaKatana", "https://mangakatana.com"),
    "889f027efe74448883db0f3fecf3d279": ("MangaPill", "https://mangapill.com"),
    "a4f873c854b248769284896607dfb4dd": ("MangaHub", "https://mangahub.io"),
    "fa8bb4d1ceea4c8fa0e98c00755f95d4": ("MangaNato", "https://www.natomanga.com"),
    "74674292e13c496699b8c5e4efd4b583": ("MangaKakalot", "https://www.mangakakalot.gg"),
    "18f636ec7fdf47fabe95d940ad0b548f": ("WEBTOON", "https://www.webtoons.com"),
    "37538acb3171418bbf5a52b3e255afb6": ("LHTranslation", "https://lhtranslation.net"),
    "f1371b4a0cd04254ae4b1f5065a46dc8": ("GDScans", "https://gdscans.com"),
    "8f7396a288e947bba73556c9b0ec41d4": ("ZinManga", "https://www.zinmanga.net"),
    "88a001d7619244ef98d13ecd869b8e64": ("Comix", "https://comix.li"),
    "32b25f04931b414a803286a6f8cabd8d": ("MangaPark", "https://mangapark.net"),
    "a791d82a6e584cd0909029560bbb4926": ("OniSaga", "https://onisaga.com"),
    "0b6ee312575e4f3583a89c62ce2ed18f": ("MangaBall", "https://mangaball.com"),
    "fb34a56c83f54b19b57a9a92070fe899": ("FlameComics", "https://flamecomics.xyz"),
    "694ff34a6ae4469fbdaecf8d3aebb6eb": ("KaliScanIo", "https://kaliscan.io"),
}
EXTRA = {
    "23eb3a472201427e8824ecdd5223bad7", "64b2532a580f4ebd89850b2a567478",
    "29826228ef9e4d1bad17f4c22e8d9951", "889f027efe74448883db0f3fecf3d279",
    "a4f873c854b248769284896607dfb4dd", "fa8bb4d1ceea4c8fa0e98c00755f95d4",
    "74674292e13c496699b8c5e4efd4b583",
    "88a001d7619244ef98d13ecd869b8e64", "32b25f04931b414a803286a6f8cabd8d",
    "a791d82a6e584cd0909029560bbb4926", "0b6ee312575e4f3583a89c62ce2ed18f",
    "fb34a56c83f54b19b57a9a92070fe899", "694ff34a6ae4469fbdaecf8d3aebb6eb",
}


def catalog_for(module_id, app, catalogs, extractor):
    existing = app / "data" / (module_id + ".db")
    if existing.is_file():
        return existing
    target = catalogs / (module_id + ".db")
    if target.is_file():
        return target
    if module_id not in EXTRA or extractor is None:
        return None
    archive = catalogs / (module_id + ".7z")
    url = f"https://raw.githubusercontent.com/dazedcat19/FMD2-DB/master/7z/{module_id}.7z"
    try:
        with urlopen(Request(url, headers={"User-Agent": "FMD2 catalog comparison"}), timeout=20) as source:
            with archive.open("wb") as sink:
                while chunk := source.read(256 * 1024):
                    sink.write(chunk)
    except (HTTPError, OSError) as error:
        if archive.exists():
            archive.unlink()
        print(f"Catalog unavailable for {MODULES[module_id][0]}: {type(error).__name__}", flush=True)
        return None
    try:
        subprocess.run(
            [str(extractor), "e", str(archive), "-y", "-o" + str(catalogs), module_id + ".db"],
            check=True, stdout=subprocess.DEVNULL,
        )
    finally:
        archive.unlink()
    return target if target.is_file() else None


def discover(input_path, output_path, app, catalogs, extractor=None):
    catalogs.mkdir(exist_ok=True, parents=True)
    wanted = json.loads(input_path.read_text(encoding="utf-8-sig"))
    title_aliases = {}
    for key_id, record in wanted.items():
        for title in record["titles"]:
            for alias in verified_title_keys(title):
                title_aliases.setdefault(alias, set()).add(key_id)
    candidates = {}
    counts = {}
    for module_id, (site, base) in MODULES.items():
        path = catalog_for(module_id, app, catalogs, extractor)
        if path is None:
            continue
        matched = 0
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.text_factory = lambda value: value.decode("utf-8", errors="replace")
            for link, title, alt_titles, authors, count in db.execute(
                "SELECT link,title,alttitles,authors,numchapter FROM masterlist"
            ):
                if not link or "\ufffd" in link:
                    continue
                clean_title = title if title and "\ufffd" not in title else ""
                names = [(clean_title, "title")] if clean_title else []
                if alt_titles:
                    names += [(alt, "alternate title") for alt in alt_titles.splitlines()
                              if alt and "\ufffd" not in alt]
                for name, kind in names:
                    matches = title_aliases.get(key(name), set())
                    if len(matches) != 1:
                        continue
                    code = next(iter(matches))
                    author = author_key(authors) if authors and "\ufffd" not in authors else ""
                    expected = {author_key(name) for name in wanted[code]["authors"]} - {""}
                    candidates.setdefault(code, {})[module_id, link] = {
                        "site": site, "module": module_id, "link": link,
                        "url": urljoin(base + "/", link), "title": clean_title or name,
                        "matched_via": kind, "catalog_chapter_count": count,
                        "author_match": (bool(any(a in author or author in a for a in expected))
                                         if author and expected else None),
                    }
                    matched += 1
        counts[site] = matched
        print(f"{site}: {matched} title matches in stored catalog.", flush=True)
    result = {"matches": {k: list(v.values()) for k, v in candidates.items()}, "catalogs": counts}
    output_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
