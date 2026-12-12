import json
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date
from pathlib import PureWindowsPath
from zipfile import ZipFile

from manga_finder.library import archive_matching, archive_metadata, fmd2_queue, inventory, planner, status


def test_recheck_dormant_queue_keeps_active_routes_and_verified_archives(tmp_path):
    with closing(sqlite3.connect(tmp_path / "favorites.db")) as db, db:
        db.execute("CREATE TABLE favorites (moduleid, link, title)")
    with closing(sqlite3.connect(tmp_path / "downloads.db")) as db, db:
        db.execute("""CREATE TABLE downloads (id, moduleid, link, title, chapterslinks,
                       chaptersnames, chaptersstatus, saveto, taskstatus)""")
        db.executemany("INSERT INTO downloads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            (1, "site", "series", "Example", "archived\nmissing", "Ch01\nCh02", "D\nF", "N:/Example", 0),
            (2, "site", "series", "Example", "failed", "Ch03", "F", "N:/Example", 7),
            (3, "site", "series", "Example", "active", "Ch04", "", "N:/Example", 1),
        ))
    args = ({"example/ch01.cbz"}, tmp_path, [PureWindowsPath("N:/")])
    _, original, _, _, _ = archive_matching.existing_fmd(*args)
    _, pending, confirmed, _, _ = archive_matching.existing_fmd(*args, include_dormant=False)
    assert len(original) == 4
    assert pending == {("site", "series", "active")}
    assert confirmed == {("site", "series", "archived")}


def test_release_dormant_routes_preserves_other_chapters_and_ignores_protected_tasks():
    db = sqlite3.connect(":memory:")
    with closing(db), db:
        db.execute("""CREATE TABLE downloads (
            id INTEGER PRIMARY KEY, moduleid, link, chapterslinks, chaptersnames, chaptersstatus,
            chapterptr, numberofpages, currentpage, progress, pagelinks, pagecontainerlinks, filenames,
            status, taskstatus)""")
        db.executemany("""INSERT INTO downloads
            (id,moduleid,link,chapterslinks,chaptersnames,chaptersstatus,taskstatus)
            VALUES (?, 'site', 'series', ?, ?, ?, ?)""", (
            (1, "move\nleave\narchived", "Ch01\nCh02\nCh03", "F\nP\nD", 7),
            (2, "protected", "Ch04", "P", 0),
            (3, "entire", "Ch05", "P", 0),
        ))
        requested = {("site", "series", name) for name in ("move", "archived", "protected", "entire")}
        assert fmd2_queue.release_dormant_routes(db, requested, protected={2}) == {
            ("site", "series", "move"), ("site", "series", "entire"),
        }
        assert db.execute("SELECT id,chapterslinks,chaptersstatus FROM downloads ORDER BY id").fetchall() == [
            (1, "leave\r\narchived\r\n", "P\r\nD\r\n"), (2, "protected", "P"),
        ]
        originals = dict(db.execute("SELECT task,original_row FROM dormant_download_backups"))
        assert set(originals) == {1, 3}
        assert json.loads(originals[1])["chapterslinks"] == "move\nleave\narchived"


def test_paused_plan_uses_preferred_source_per_chapter_and_holds_archive_candidates(monkeypatch):
    monkeypatch.setattr(
        archive_matching, "read_archive_paths",
        lambda *args: (set(), {"example": {"4", "6"}}, set()),
    )
    monkeypatch.setattr(
        archive_matching, "existing_fmd",
        lambda *args: (defaultdict(set), set(), set(), [], {}),
    )
    item = planner.Series("Example", {"example"}, expected={"0", "1", "2", "3", "4", "5", "6"})
    asura = planner.Edition("Asura Scans", planner.ASURA, "comics/example", "https://asurascans.com/comics/example")
    dex = planner.Edition("MangaDex", planner.DEX, "/title/123", "https://mangadex.org/title/123")
    here = planner.Edition("MangaHere", "here", "/manga/example", "https://example.test/manga/example")
    for source, numbers in ((asura, ("0", "1")), (dex, ("1", "2", "4")), (here, ("5",))):
        for number in numbers:
            item.observe(source, number, f"chapter/{number}")
    item.statuses[asura.url] = {"site": asura.site, "label": "Completed"}
    item.statuses[dex.url] = {"site": dex.site, "label": "Ongoing"}
    item.direct_links["3"].add("https://example.test/manga/chapter-3")
    item.direct_links["6"].add("https://example.test/manga/chapter-6")
    lead = {"site": "MangaFire", "url": "https://example.test/catalog/example", "author_match": True}
    alternates = {}
    plan, report, summary = planner.construct_plan(
        {"example": item}, {"matches": {"example": [lead]}}, None, None, [], None, alternates,
    )
    assert [t["source"] for t in plan["new_tasks"]] == ["Asura Scans", "MangaDex", "MangaHere"]
    assert [[link for link, _ in t["chapters"]] for t in plan["new_tasks"]] == [
        ["chapter/0", "chapter/1"], ["chapter/2"], ["chapter/5"],
    ]
    assert summary["chapters"]["possible_archive_match"] == 1
    assert summary["chapters"]["archive_candidate_without_live_source"] == 1
    assert report[0]["source_labels_conflict"]
    assert report[0]["chapters_without_live_coverage"] == ["3"]
    assert report[0]["archive_candidate_chapters_without_live_coverage"] == ["6"]
    assert set(report[0]["direct_external_links_for_gaps"]) == {"3"}
    assert report[0]["direct_external_links_for_gaps"]["3"] and report[0]["catalog_sites_to_check"] == [lead]
    assert [entry["site"] for entry in alternates["example/example -.- ch0001"]] == ["Asura Scans", "MangaDex"]


def test_source_hold_prefers_reachable_readers_and_preserves_completed_archives(monkeypatch):
    blocked = planner.Edition("Asura Scans", planner.ASURA, "/comics/example", "https://asurascans.com/comics/example")
    dex = planner.Edition("MangaDex", planner.DEX, "/title/123", "https://mangadex.org/title/123")
    here = planner.Edition("MangaHere", "here", "/manga/example", "https://mangahere.example/manga/example")
    item = planner.Series("Example", {"example"}, expected={"1", "2", "3", "4"})
    for number in item.expected:
        item.observe(blocked, number, f"/asura/{number}")
    item.observe(dex, "1", "chapter/1")
    item.observe(dex, "3", "chapter/3")
    item.observe(here, "1", "chapter/1")
    item.image_samples["1"] = {"higher_resolution_source": blocked.site}
    item.direct_links["2"].add("https://creator.example/chapter-2")
    def chapter_key(number):
        return (
            blocked.module,
            archive_matching.normalized_key(blocked.module, blocked.link),
            archive_matching.normalized_key(blocked.module, f"/asura/{number}", chapter=True),
        )

    monkeypatch.setattr(archive_matching, "read_archive_paths", lambda *args: (set(), {}, set()))
    monkeypatch.setattr(
        archive_matching, "existing_fmd",
        lambda *args: (defaultdict(set), {chapter_key("1")}, {chapter_key("3"), chapter_key("4")}, [], {}),
    )
    alternates = {}
    plan, report, summary = planner.construct_plan(
        {"example": item}, {"matches": {}}, None, None, [], None, alternates,
        source_holds={blocked.module: {"site": blocked.site, "reason": "HTTP 403"}},
    )
    assert [(task["source"], [link for link, _ in task["chapters"]]) for task in plan["new_tasks"]] == [
        ("MangaDex", ["chapter/1"]),
    ]
    assert summary["chapters"] == {"paused": 1, "source_held": 1, "verified_archive": 2}
    assert report[0]["chapters_with_only_held_sources"] == ["2"]
    assert report[0]["observed_coverage"][0]["hold_reason"] == "HTTP 403"
    assert report[0]["direct_external_links_for_gaps"] == {"2": ["https://creator.example/chapter-2"]}
    assert [entry["site"] for entry in alternates["example/example -.- ch0001"]] == ["MangaDex", "MangaHere"]


def test_tapas_short_and_full_episode_routes_identify_the_same_release():
    tapas = "9f2d722f3e90432ba913d5bdddc048b4"
    route = archive_matching.normalized_key

    assert route(tapas, "/3218662", chapter=True) == route(
        tapas, "https://tapas.io/episode/3218662", chapter=True,
    )
    assert route(tapas, "/episode/3218662", chapter=True) != route(tapas, "/3246577", chapter=True)
    assert route(tapas, "https://tapas.io/series/im-quitting-the-heros-party") == "series/im-quitting-the-heros-party"
    assert route("another-module", "/3218662", chapter=True) == "3218662"


def test_archive_filenames_preserve_decimal_chapters_and_reject_combined_ranges():
    assert archive_matching.archive_number("Group_Ch.13.2.cbz") == "13.2"
    assert archive_matching.archive_number("chapmanganato.to_Chapter 100_ Luckily You're Safe.cbz") == "100"
    assert planner.observed_number("source", "/chapter", "Chapter 13.2_Extra") == "13.2"
    assert archive_matching.archive_number("Chapter 1-5.cbz") is None
    assert archive_matching.archive_number("Series -.- Ch0000.cbz") == "0"
    assert archive_matching.safe_folder("CON") == "_CON"
    assert archive_matching.safe_existing_path(
        r"N:\Series", "Series -.- Ch0001", [PureWindowsPath("N:/")],
    ) == "series/series -.- ch0001.cbz"


def test_volume_archive_captions_can_begin_with_a_number():
    files = {
        "Kirei Cake_Vol.7 Ch.91 - 1-on-1 in the Ward.cbz": "91",
        "Kirei Cake_Vol.12 Ch.148 - 2% Means 1_50, You Know_.cbz": "148",
        "Kirei Cake_Vol.24 Ch.300 - 300 Zzz's Should Be Easily Surpassed.cbz": "300",
    }
    assert {file: archive_matching.archive_number(file) for file in files} == files

    for file in (
        "Group_Vol.7 Ch.91-92.cbz",
        "Group_Vol.7 Ch.91 - 92.cbz",
        "Group_Vol.7 Ch.91 - 92 - Combined.cbz",
        "Group_Vol.7 Ch.91 - 92 and 93.cbz",
        "Group_Vol.7 Ch.91 - 92 [Complete].cbz",
        "Group_Vol.7 Ch.91 to 92.cbz",
        "Chapter 91 - 92 and 93.cbz",
    ):
        assert archive_matching.archive_number(file) is None


def test_saved_reader_urls_surface_verbatim_without_entering_the_queue(tmp_path, monkeypatch):
    reader = "https://reader.example/manga/example/chapter-66.4"
    index = tmp_path / "backup.sqlite"
    with closing(sqlite3.connect(index)) as db, db:
        db.execute("CREATE TABLE series (id, title, custom_title, author, source, url, favorite)")
        db.executemany("INSERT INTO series VALUES (?, ?, '', '', 'Legacy Reader', '/example', 1)",
                       [(1, "Old Name"), (2, "New Name")])
        db.execute("CREATE TABLE chapters (series_id, url, name, number)")
        db.executemany("INSERT INTO chapters VALUES (1, ?, ?, ?)", [
            (reader, "Chapter 66.4", 66.4000015258789),
            ("/chapter-67", "Chapter 67", 67),
            ("https://user@reader.example/chapter-68", "Chapter 68", 68),
        ])
    series, ids, aliases = planner.backup_series(index, {})
    planner.add_verified_aliases(series, ids, aliases, [{
        "title": "New Name", "aliases": ["Old Name"], "sources": ["https://reader.example/manga/example"],
    }])
    monkeypatch.setattr(archive_matching, "read_archive_paths", lambda *args: (set(), {}, set()))
    monkeypatch.setattr(archive_matching, "existing_fmd",
                        lambda *args: (defaultdict(set), set(), set(), [], {}))
    plan, report, _ = planner.construct_plan(series, {"matches": {}}, None, None, [], None)
    assert report[0]["saved_reader_links_to_verify"] == {"66.4": [reader]}
    assert report[0]["chapters_without_live_coverage"] == ["67–68", "66.4"]
    assert plan["new_tasks"] == []


def test_numbered_parts_do_not_share_an_archive_or_live_source(monkeypatch):
    monkeypatch.setattr(
        archive_matching, "read_archive_paths",
        lambda *args: (set(), {"example": {archive_matching.archive_number("Chapter 65.1.cbz")}}, set()),
    )
    monkeypatch.setattr(
        archive_matching, "existing_fmd",
        lambda *args: (defaultdict(set), set(), set(), [], {}),
    )
    names = ("Chapter 65.1", "Chapter 65.2", "Chapter 65.10")
    item = planner.Series("Example", {"example"})
    source = planner.Edition("MangaDex", planner.DEX, "/title/123", "https://mangadex.org/title/123")
    for name, value in zip(names, (65.099998474, 65.2, 65.099998474)):
        item.expected.add(planner.backup_chapter_number(source.module, "/chapter", name, value))
        item.observe(source, planner.observed_number(source.module, "/chapter", name), name)
    plan, report, summary = planner.construct_plan(
        {"example": item}, {"matches": {}}, None, None, [], None,
    )
    assert archive_matching.archive_number("Chapter 65.10.cbz") == "65.10"
    assert report[0]["observed_coverage"][0]["furthest"] == "65.10"
    assert summary["chapters"] == {"possible_archive_match": 1, "paused": 2}
    assert plan["new_tasks"][0]["chapters"] == [
        ["Chapter 65.2", "Example -.- Ch0065.2"], ["Chapter 65.10", "Example -.- Ch0065.10"],
    ]


def test_verified_chapter_equivalence_requires_every_part_and_preserves_bonus_chapters(monkeypatch):
    archived = set()
    monkeypatch.setattr(archive_matching, "read_archive_paths",
                        lambda *args: (set(), {"example": archived}, set()))
    monkeypatch.setattr(archive_matching, "existing_fmd",
                        lambda *args: (defaultdict(set), set(), set(), [], {}))
    item = planner.Series("Example", {"example"}, authors={"Author"},
                          expected={"65", "65.1", "65.2", "65.10"})
    series = {"example": item}
    aliases = {"example": {"example"}}
    mirror = planner.Edition("Asura Scans", planner.ASURA, "comics/example", "https://mirror.test/example")
    canonical = planner.Edition("XComic", planner.XCOMIC, "/source/example", "https://canonical.test/example")
    for number in item.expected:
        item.observe(mirror, number, f"/mirror/{number}")
    item.observe(canonical, "65.1", "/official/first")
    evidence = {"chapters": [{"title": "Example", "author": "Author", "duplicate": "65",
                              "canonical": ["65.1", "65.2"], "canonical_url": canonical.url,
                              "comparison": "Both parts match the whole chapter in page order."}]}

    planner.add_verified_chapter_equivalences(series, aliases, [evidence])
    assert not item.chapter_equivalences
    item.observe(canonical, "65.2", "/official/second")
    planner.add_verified_chapter_equivalences(series, aliases, [evidence])

    plan, report, summary = planner.construct_plan(series, {"matches": {}}, None, None, [], None)
    assert {t["link"]: [chapter[0] for chapter in t["chapters"]] for t in plan["new_tasks"]} == {
        mirror.link: ["/mirror/65.10"], canonical.link: ["/official/first", "/official/second"],
    }
    assert summary["chapters"]["same_chapter_in_verified_edition"] == 1
    assert report[0]["verified_chapter_equivalences"][0]["canonical"] == ("65.1", "65.2")

    archived.add("65")
    plan, _, summary = planner.construct_plan(series, {"matches": {}}, None, None, [], None)
    assert [task["chapters"] for task in plan["new_tasks"]] == [[["/mirror/65.10", "Example -.- Ch0065.10"]]]
    assert summary["chapters"]["possible_archive_match"] == 2


def test_probe_accepts_english_site_alias_and_repeated_chapter_number():
    site = planner.XCOMIC
    item = planner.Series("Example", {"example"}, authors={"Author"})
    series = {"example": item}
    aliases = {"example": {"example"}}
    case = dict(module=site, link="/source/english", wanted_key="example",
                site="XComic", url="https://xcomic.me/source/english")
    result = dict(module=site, link=case["link"], author="Author", result="0", site_status="2",
                  title="Published Title [EN]", alternate_titles="Example; Other Title",
                  chapters=[["chapter-a", "Chapter 12: Episode 12"]])
    planner.add_observations(series, aliases, {"cases": [case], "results": [result]})
    assert list(item.sources.values()) == [{"12": "chapter-a"}]
    assert item.statuses[case["url"]] == {"site": "XComic", "label": "hiatus"}
    assert planner.observed_number(site, "/chapter", "Chapter 13: Episode 12") is None
    result.update(title="Published Title [FR]", chapters=[["chapter-b", "Chapter 13"]])
    planner.add_observations(series, aliases, {"cases": [case], "results": [result]})
    assert item.expected == {"12"}


def test_verified_story_numbers_keep_webtoon_afterwords_separate():
    series_link = "/en/fantasy/example/list?title_no=7"
    afterword = "/en/fantasy/example/afterword/viewer?title_no=7&episode_no=53"
    next_story = "/en/fantasy/example/season-two/viewer?title_no=7&episode_no=54"
    case = {"module": planner.WEBTOON, "link": series_link, "site": "WEBTOON",
            "url": "https://www.webtoons.com" + series_link, "wanted_key": "example"}
    observed = {"module": planner.WEBTOON, "link": series_link, "title": "Example", "author": "", "result": "0",
                "chapters": [[afterword, "Season 1 Afterword"], [next_story, "(S2) Ep. 52 - New Beginning"]],
                "verified_chapter_numbers": {afterword: "51.5", next_story: "52"}}
    entry = planner.Series("Example", {"example"})
    planner.add_observations({"example": entry}, {"example": {"example"}},
                             {"cases": [case], "results": [observed]})
    assert entry.expected == {"51.5", "52"}
    assert list(entry.sources.values()) == [{"51.5": afterword, "52": next_story}]


def test_season_local_numbers_require_verified_archive_numbering():
    module = "abbde9b6468f45939e5603416d73ac47"
    case = {"module": module, "link": "/series/GOSU/Gosu", "site": "Weeb Central",
            "url": "https://weebcentral.com/series/GOSU/Gosu", "wanted_key": "gosu"}
    early = "/chapters/SEASON1START"
    late = "/chapters/SEASON2START"
    unverified = "/chapters/SEASON2NEXT"
    observed = {"module": module, "link": case["link"], "title": "Gosu", "author": "", "result": "0",
                "chapters": [[late, "S2 - Chapter 1"], [early, "S1 - Chapter 1"],
                             [unverified, "Season 2: Chapter 2"]]}
    entry = planner.Series("Gosu", {"gosu"})
    series = {"gosu": entry}
    aliases = {"gosu": {"gosu"}}
    response = {"cases": [case], "results": [observed]}

    planner.add_observations(series, aliases, response)
    assert not entry.sources
    assert not entry.expected

    observed["verified_chapter_numbers"] = {early: "1", late: "87"}
    planner.add_observations(series, aliases, response)
    assert list(entry.sources.values()) == [{"1": early, "87": late}]
    assert entry.expected == {"1", "87"}


def test_verified_aliases_reconcile_two_favorites_under_one_title():
    item = planner.Series("Official Name", {"officialname"}, expected={"1"}, backup_ids={1})
    old = planner.Series("Earlier Name", {"earliername", "thirdname"}, expected={"2"}, backup_ids={2})
    series = {"officialname": item, "earliername": old}
    aliases = {"officialname": {"officialname"}, "earliername": {"earliername"}, "thirdname": {"earliername"}}
    dex = {"example-id": "earliername"}
    group = {"title": "Official Name", "aliases": ["Earlier Name", "Another Display Name"],
             "sources": ["https://example.test/title"]}

    planner.add_verified_aliases(series, dex, aliases, [group])

    assert list(series) == ["officialname"]
    assert item.expected == {"1", "2"} and item.backup_ids == {1, 2}
    assert all(identities == {"officialname"} for identities in aliases.values())
    assert planner.exact_identity("Third Name", None, series, aliases) == "officialname"
    assert planner.exact_identity("Another Display Name", None, series, aliases) == "officialname"
    case = {"module": planner.XCOMIC, "link": "/source/old", "site": "XComic",
            "url": "https://example.org/source/old", "wanted_key": "earliername"}
    observation = {"module": planner.XCOMIC, "link": "/source/old", "title": "Earlier Name [EN]",
                   "author": "", "result": "0", "chapters": [["chapter-id", "Chapter 32"]]}
    planner.add_observations(series, aliases, {"cases": [case], "results": [observation]})
    assert {number for chapters in series["officialname"].sources.values() for number in chapters} == {"32"}
    assert dex["example-id"] == "officialname"


def test_title_identity_ignores_placeholder_authors_and_retains_real_author_checks():
    item = planner.Series("Example", {"example"}, authors={"Updating", "Unknown"})
    series = {"example": item}
    aliases = {"example": {"example"}}

    assert planner.exact_identity("Example", "Sample Author", series, aliases) == "example"
    item.authors.add("Different Author")
    assert planner.exact_identity("Example", "Sample Author", series, aliases) is None
    assert planner.exact_identity("Example", "Updating", series, aliases) == "example"


def test_asura_credit_mismatch_requires_proof_for_the_exact_series_route():
    entry = planner.Series("Example", {"example"}, authors={"Adaptation Writer, Artist"})
    series = {"example": entry}
    aliases = {"example": {"example"}}
    route = "example-catalog-suffix"
    catalog = {"series": [{
        "type": "manhwa", "title": "Example", "slug": "example", "author": "Novel Author",
        "site_url": "/comics/" + route,
        "chapters": [{"number": 1, "pages": 20, "premium": False, "url": "example/chapters/1"}],
    }]}
    group = {"title": "Example", "aliases": [], "sources": ["https://asurascans.com/comics/" + route]}
    planner.add_verified_aliases(series, {}, aliases, [group])
    planner.add_asura(series, aliases, catalog, {})
    assert not entry.sources

    group["sources"].append("https://publisher.example/comic/example")
    planner.add_asura(series, aliases, catalog, {})
    assert list(entry.sources.values()) == [{"1": "example/chapters/1"}]

    catalog["series"][0].update(site_url="/comics/another-edition", slug="another-edition")
    planner.add_asura(series, aliases, catalog, {})
    assert len(entry.sources) == 1


def test_publisher_catalog_keeps_access_and_publication_evidence():
    coverage = [{
        "title": "Example",
        "direct_external_links_for_gaps": {"1.1": [
            "https://global.manga-up.com/manga/142/51?ref=example",
            "https://other.example/manga/142/52",
        ]},
    }]
    assert status.manga_up_targets(coverage)["142"]["chapters"] == {"51"}
    catalog = {"titleName": "Example", "tags": [{"name": "Completed"}], "chapters": [
        {"id": 54, "mainName": "Chapter 66.1", "published": "Dec 16, 2026", "consumptionType": 1, "price": 80},
        {"id": 53, "mainName": "Chapter 65.10", "published": "Sep 09, 2026", "price": 40, "isFinalChapter": True},
        {"id": 51, "mainName": "Chapter 1.1", "published": "Jul 01, 2022", "consumptionType": 3},
    ]}
    script = json.dumps({"props": {"pageProps": {"data": catalog}}})
    checked = status.read_manga_up_catalog(
        f'<script id="__NEXT_DATA__" type="application/json">{script}</script>',
        {"51", "53", "54"}, date(2026, 12, 11),
    )
    assert checked["completed"] and checked["final_chapter"] == "Chapter 65.10"
    assert checked["latest_published"]["label"] == "Chapter 65.10"
    assert [checked["linked_chapters"][key]["catalog_access"] for key in ("51", "53", "54")] == [
        "free", "member_or_locked", "scheduled",
    ]


def test_verified_publisher_status_uses_canonical_title_and_preserves_source_labels():
    series = {"sametitle": planner.Series("Same Title", authors={"Real Author"})}
    aliases = {"oldtitle": {"sametitle"}}
    report = [{"title": "Same Title", "source_labels": [{"label": "hiatus"}],
               "publication_status": "Unknown", "publisher_evidence": [{"url": "https://manga.example/series"}]}]
    verified = {"library_title": "Old Title", "author": "Real Author", "url": "https://publisher.example/finale",
                "publication_status": "The original manga ended at chapter 200.3.", "final_chapter": "200.3"}
    planner.add_verified_publisher_status(report, series, aliases, [{"editions": [
        verified, dict(verified, author="Different Author", url="https://publisher.example/different"),
        dict(verified, url="file:///untrusted"),
    ]}])
    assert report[0]["publication_status"] == verified["publication_status"]
    assert report[0]["source_labels"] == [{"label": "hiatus"}]
    assert [item["url"] for item in report[0]["publisher_evidence"]] == ["https://manga.example/series", verified["url"]]
    assert report[0]["publisher_evidence"][-1]["final_chapter"] == "200.3"


def test_publisher_numbering_limit_keeps_observed_outliers_out_of_the_queue(monkeypatch):
    monkeypatch.setattr(archive_matching, "read_archive_paths", lambda *args: (set(), {}, set()))
    monkeypatch.setattr(archive_matching, "existing_fmd",
                        lambda *args: (defaultdict(set), set(), set(), [], {}))
    entry = planner.Series("Example", {"example"}, authors={"Author"}, expected={"44", "45", "292"})
    series = {"example": entry}
    identities = {"example": {"example"}}
    mirror = planner.Edition("Mirror", "mirror", "/series/example", "https://mirror.example/series/example")
    for label in entry.expected:
        entry.observe(mirror, label, label)
    valid = {"library_title": "Example", "author": "Author", "url": "https://publisher.example/finale",
             "final_chapter": "44", "chapter_numbering_limit": 45}
    planner.apply_publisher_numbering_limits(series, identities, [{"editions": [
        valid, dict(valid, author="Second Writer", chapter_numbering_limit=300),
    ]}])
    plan, report, summary = planner.construct_plan(series, {"matches": {}}, None, None, [], None)
    assert [chapter[0] for chapter in plan["new_tasks"][0]["chapters"]] == ["44", "45"]
    assert report[0]["observed_coverage"][0]["furthest"] == "292"
    assert report[0]["chapters_needing_numbering_review"] == ["292"]
    assert summary["chapters"]["needs_chapter_numbering_review"] == 1


def test_archived_route_proof_holds_other_editions_with_the_same_label_for_review(monkeypatch):
    found_path = "example/chapter 5.cbz"
    monkeypatch.setattr(archive_matching, "read_archive_paths", lambda *args: ({found_path}, {}, set()))
    monkeypatch.setattr(archive_matching, "existing_fmd",
                        lambda *args: (defaultdict(set), set(), set(), [], {}))
    title = planner.Series("Example", {"example"}, authors={"Author"}, expected={"7", "8", "99"},
                           chapter_numbering_limit=10)
    series = {"example": title}
    recut = planner.Edition("Weeb Central", "recut", "/series/example", "https://recut.example/series/example")
    complete = planner.Edition("XComic", "complete", "/source/example", "https://complete.example/source/example")
    title.observe(recut, "7", "/chapters/recut-7")
    title.observe(recut, "8", "/chapters/recut-8")
    title.observe(recut, "99", "/chapters/recut-99")
    title.observe(complete, "7", "complete-7")
    verified = {"title": "Example", "author": "Author", "module": "recut", "series_link": "/series/example",
                "number": "7", "chapter_link": "/chapters/recut-7", "archive_path": found_path,
                "comparison": "Story panels match the archived release."}
    planner.add_verified_archived_routes(series, {"example": {"example"}}, [{"chapters": [
        verified,
        dict(verified, number="8", chapter_link="/chapters/recut-8", archive_path="example/missing.cbz"),
        dict(verified, number="99", chapter_link="/chapters/recut-99"),
    ]}])
    alternates = {}
    plan, report, summary = planner.construct_plan(series, {"matches": {}}, None, None, [], None, alternates)

    assert {task["source"]: [row[0] for row in task["chapters"]] for task in plan["new_tasks"]} == {
        "Weeb Central": ["/chapters/recut-8"],
    }
    assert summary["chapters"] == {"verified_archived_edition": 1, "needs_archive_edition_review": 1, "paused": 1}
    assert report[0]["chapters_needing_numbering_review"] == []
    assert {item["number"] for item in report[0]["verified_archived_routes"]} == {"7", "99"}
    assert report[0]["alternate_editions_needing_archive_review"] == {"7": [complete.url]}
    assert alternates == {}


def test_archived_route_requires_all_proven_archive_parts(monkeypatch, tmp_path):
    monkeypatch.setattr(archive_matching, "existing_fmd",
                        lambda *args: (defaultdict(set), set(), set(), [], {}))
    archive = tmp_path / "collection"
    folder = archive / "Original release"
    folder.mkdir(parents=True)
    files = [folder / f"Chapter 74.{index}.cbz" for index in (1, 2)]
    for file in files:
        file.write_bytes(b"archived artwork")
    series = {"example": planner.Series("Example", {"example"}, expected={"74.5"})}
    edition = planner.Edition("Weeb Central", "weeb", "/series/example", "https://weeb.example/series/example")
    series["example"].observe(edition, "74.5", "/chapters/combined")
    parts = [{"path": file.relative_to(archive).as_posix(), "size": file.stat().st_size,
              "modified_ns": file.stat().st_mtime_ns} for file in files]
    proof = {"title": "Example", "module": edition.module, "series_link": edition.link,
             "number": "74.5", "chapter_link": "/chapters/combined", "archive_parts": parts,
             "comparison": "The reader combines two archived story extras."}
    planner.add_verified_archived_routes(series, {"example": {"example"}}, [{"chapters": [proof]}])
    catalog = {"matches": {}}
    database = tmp_path / "catalog.sqlite"
    inventory.catalog_archives(archive, database)
    plan, report, _ = planner.construct_plan(series, catalog, database, tmp_path, [], None)
    assert plan["new_tasks"] == []
    assert report[0]["verified_archived_routes"][0]["archive_parts"] == parts

    files[1].write_bytes(b"a different edition of the same file")
    database = tmp_path / "changed.sqlite"
    inventory.catalog_archives(archive, database)
    plan, report, _ = planner.construct_plan(series, catalog, database, tmp_path, [], None)
    assert report[0]["verified_archived_routes"] == []
    assert plan["new_tasks"][0]["chapters"][0][0] == "/chapters/combined"

    files[1].unlink()
    database = tmp_path / "incomplete.sqlite"
    inventory.catalog_archives(archive, database)
    plan, report, _ = planner.construct_plan(series, catalog, database, tmp_path, [], None)
    assert report[0]["verified_archived_routes"] == []
    assert plan["new_tasks"][0]["chapters"][0][0] == "/chapters/combined"


def test_archive_catalog_rechecks_an_omitted_previous_path(monkeypatch, tmp_path):
    root = tmp_path / "archive"
    title = root / "A title"
    title.mkdir(parents=True)
    chapter = title / "Chapter 1.cbz"
    chapter.write_bytes(b"test archive")
    previous = tmp_path / "previous.sqlite"
    inventory.catalog_archives(root, previous)
    scandir = inventory.os.scandir

    @contextmanager
    def incomplete_listing(path):
        if path == title:
            yield iter(())
        else:
            with scandir(path) as entries:
                yield entries

    monkeypatch.setattr(inventory.os, "scandir", incomplete_listing)
    current = tmp_path / "current.sqlite"
    counts = inventory.catalog_archives(root, current, previous)
    assert counts["archive_count"] == 1
    assert counts["paths_recovered_from_previous_inventory"] == 1
    assert chapter.read_bytes() == b"test archive"


def test_comicinfo_resolves_an_ambiguous_archive_read_only(tmp_path):
    root = tmp_path / "archive"
    title = root / "Example"
    title.mkdir(parents=True)
    path = title / "Ch.65 - 10-Year-Old Hero.cbz"
    with ZipFile(path, "w") as archive:
        archive.writestr("ComicInfo.xml", "<ComicInfo><Number>65.10</Number></ComicInfo>")
    before = path.read_bytes()
    index = tmp_path / "archive.sqlite"
    inventory.catalog_archives(root, index)
    assert archive_matching.archive_number(path.name) is None
    assert archive_metadata.resolve_archive_chapters(index, root) == {"resolved": 1}
    _, chapters, _ = archive_matching.read_archive_paths(index, tmp_path)
    assert chapters["example"] == {"65.10"}
    assert archive_metadata.resolve_archive_chapters(index, root) == {}
    assert path.read_bytes() == before


def test_verified_archive_number_correction_preserves_the_actual_new_chapter(tmp_path):
    root = tmp_path / "archive"
    title = root / "Example"
    title.mkdir(parents=True)
    path = title / "Chapter 102.cbz"
    path.write_bytes(b"the archived side story")
    index = tmp_path / "archive.sqlite"
    inventory.catalog_archives(root, index)
    info = path.stat()
    relative = path.relative_to(root).as_posix()
    proof = {"path": relative, "size": info.st_size, "modified_ns": info.st_mtime_ns,
             "number": "101.1", "comparison": "Matched all story pages to the side story."}
    corrections = planner.read_archive_number_corrections([{"archives": [proof]}])
    existing, chapters, _ = archive_matching.read_archive_paths(index, tmp_path, number_corrections=corrections)
    assert relative.casefold() not in existing
    assert chapters["example"] == {"101.1"}
    assert path.read_bytes() == b"the archived side story"

    new_root = tmp_path / "new"
    new_path = new_root / relative
    new_path.parent.mkdir(parents=True)
    new_path.write_bytes(b"the new chapter")
    existing, chapters, _ = archive_matching.read_archive_paths(index, tmp_path, new_root, corrections)
    assert relative.casefold() in existing
    assert chapters["example"] == {"101.1", "102"}

    conflicting = planner.read_archive_number_corrections([{"archives": [proof, dict(proof, number="101.2")]}])
    assert conflicting == {}
    path.write_bytes(b"replacement content at the original path")
    new_index = tmp_path / "updated.sqlite"
    inventory.catalog_archives(root, new_index, previous=index)
    existing, chapters, _ = archive_matching.read_archive_paths(new_index, tmp_path, number_corrections=corrections)
    assert relative.casefold() in existing
    assert chapters["example"] == {"102"}


def test_verified_notice_does_not_cover_the_main_chapter(tmp_path):
    root = tmp_path / "archive"
    relative = "Example/Example -.- Ch0085.cbz"
    path = root / relative
    path.parent.mkdir(parents=True)
    path.write_bytes(b"an archived hiatus notice")
    index = tmp_path / "archive.sqlite"
    inventory.catalog_archives(root, index)
    info = path.stat()
    identity = {"path": relative, "size": info.st_size, "modified_ns": info.st_mtime_ns,
                "comparison": "Every saved page is part of the hiatus notice."}
    notice = dict(identity, exclude_from_chapter_coverage=True)
    corrections = planner.read_archive_number_corrections([{"archives": [notice]}])
    existing, chapters, _ = archive_matching.read_archive_paths(index, tmp_path, number_corrections=corrections)
    assert relative.casefold() not in existing
    assert "example" not in chapters
    assert path.read_bytes() == b"an archived hiatus notice"

    replacement_root = tmp_path / "new"
    replacement = replacement_root / relative
    replacement.parent.mkdir(parents=True)
    replacement.write_bytes(b"the main chapter")
    existing, chapters, _ = archive_matching.read_archive_paths(index, tmp_path, replacement_root, corrections)
    assert relative.casefold() in existing
    assert chapters["example"] == {"85"}

    conflicting = planner.read_archive_number_corrections([{"archives": [notice, dict(identity, number="84.5")]}])
    assert conflicting == {}
    malformed = planner.read_archive_number_corrections([{"archives": [dict(notice, number="85")]}])
    assert malformed == {}


def test_observed_edition_under_review_stays_visible_without_being_queued(monkeypatch):
    monkeypatch.setattr(archive_matching, "read_archive_paths", lambda *args: (set(), {}, set()))
    monkeypatch.setattr(archive_matching, "existing_fmd",
                        lambda *args: (defaultdict(set), set(), set(), [], {}))
    title = planner.Series("Example", {"example"}, expected={"1.2", "2.2", "3.2"})
    series = {"example": title}
    mirror = planner.Edition("MangaGoku", "mirror", "/series/example", "https://mirror.test/example")
    native = planner.Edition("XComic", "native", "/source/example", "https://native.test/example")
    for label in ("1.2", "2.2", "3.2"):
        title.observe(mirror, label, "mirror-" + label)
    title.observe(native, "2.2", "native-2.2")
    evidence = {"title": "Example", "module": "mirror", "series_link": "/series/example",
                "reason": "Reader is accessible. Its artwork may already be archived."}
    planner.add_edition_reviews(series, {"example": {"example"}}, [{"chapters": [
        dict(evidence, number="1.2", chapter_link="mirror-1.2"),
        dict(evidence, number="2.2", chapter_link="mirror-2.2"),
        dict(evidence, number="3.2", chapter_link="unrelated-route"),
    ]}])
    plan, report, summary = planner.construct_plan(series, {"matches": {}}, None, None, [], None)
    assert {task["source"]: [link for link, _ in task["chapters"]] for task in plan["new_tasks"]} == {
        "MangaGoku": ["mirror-3.2"], "XComic": ["native-2.2"],
    }
    assert next(row["count"] for row in report[0]["observed_coverage"] if row["site"] == "MangaGoku") == 3
    assert report[0]["chapters_without_live_coverage"] == []
    assert set(report[0]["observed_editions_under_review"]) == {"1.2", "2.2"}
    assert summary["chapters"] == {"needs_archive_edition_review": 1, "paused": 2}
