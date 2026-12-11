import json
import sqlite3
from contextlib import closing

from manga_finder.library import discovery, xcomic


def test_catalog_keeps_clean_titles_when_an_optional_field_is_malformed(tmp_path, monkeypatch):
    module = "example"
    monkeypatch.setattr(discovery, "MODULES", {module: ("Example", "https://example.test")})
    app = tmp_path / "fmd2"
    data = app / "data"
    data.mkdir(parents=True)
    with closing(sqlite3.connect(data / f"{module}.db")) as db, db:
        db.execute("CREATE TABLE masterlist (link, title, alttitles, authors, numchapter)")
        db.execute("""INSERT INTO masterlist VALUES
                      ('/manga/valid', 'Example', CAST(X'FF' AS TEXT), 'Author', 10),
                      ('/manga/other', 'Example' || CAST(X'FF' AS TEXT), '', 'Author', 2)""")
    wanted = tmp_path / "wanted.json"
    wanted.write_text(json.dumps({"example": {"titles": ["Example"], "authors": ["Author"]}}))
    output = tmp_path / "matches.json"

    discovery.discover(wanted, output, app, tmp_path / "cache")

    matches = json.loads(output.read_bytes())["matches"]["example"]
    assert [(row["url"], row["author_match"]) for row in matches] == [
        ("https://example.test/manga/valid", True),
    ]


def test_xcomic_checks_exact_catalog_aliases_and_english_editions(tmp_path, monkeypatch):
    search = b'''<div><div><a class="link" href="/title/abc12">The Big Fish</a></div>
    <div class="text-xs opacity-60"><span><span>The Fish, I Missed</span></span></div></div>
    <div><a class="link" href="/title/xyz98">The Fish, I Missed: Spinoff</a></div>'''
    title = '''<h1>The Big Fish</h1>
    <span class="group-hover:text-accent"><span>The Fish, I Missed</span></span>
    <span><span>🇬🇧</span><a href="/source/one12">The Big Fish (Official)</a></span>
    <span><span>🇬🇧</span><a href="/source/two12">The Big Fish</a></span>
    <span><span>🇲🇽</span><a href="/source/span1">The Big Fish</a></span>
    <span><span>🇬🇧</span><a href="/source/nov12">The Big Fish (Novel)</a></span>'''.encode()
    calls = []

    def get(client, url, params=None, *, html=False):
        assert html
        calls.append((url, params))
        return search if params else title

    monkeypatch.setattr(xcomic.CatalogClient, "get", get)
    output = tmp_path / "cases.json"
    xcomic.discover({"needs_followup": [{"title": "The Fish, I Missed", "result": "source_held"}]},
                    output, 10, 3, [{"module": xcomic.MODULE, "link": "/source/one12"}])

    assert calls == [(xcomic.BASE + "/search", {"word": "The Fish, I Missed"}),
                     (xcomic.BASE + "/title/abc12", None)]
    cases = json.loads(output.read_bytes())
    assert [(row["link"], row["wanted_key"]) for row in cases] == [("/source/two12", "thefishimissed")]
    assert "The Fish, I Missed" in cases[0]["catalog_aliases"]


def test_xcomic_finds_gap_titles_and_probes_breadth_and_latest(tmp_path, monkeypatch):
    search = b'''<div><a class="link" href="/title/main">Hero Classroom</a></div>
    <div><div><a class="link" href="/title/spinoff">Empress of Flame</a></div>
    <div class="opacity-60"><span>Hero Classroom</span></div></div>'''
    title = '''<h1>Hero Classroom</h1>
    <div><span><span>🇬🇧</span><a href="/source/older">Hero Classroom</a></span>12 chapters Chapter 12</div>
    <div><span><span>🇬🇧</span><a href="/source/widest">Hero Classroom</a></span>246 chapters Chapter 49.1</div>
    <div><span><span>🇬🇧</span><a href="/source/latest">Hero Classroom</a></span>9 chapters Volume 20 Chapter 70</div>'''.encode()
    requests = []

    def get(client, url, params=None, *, html=False):
        requests.append((url, params))
        return search if params else title

    monkeypatch.setattr(xcomic.CatalogClient, "get", get)
    output = tmp_path / "cases.json"
    xcomic.discover({"needs_followup": [{"title": "Another Series", "result": "source_held"}]},
                    output, 1, 2, coverage=[{"title": "Hero Classroom", "counts": {"no_live_source": 250}}])

    assert requests == [(xcomic.BASE + "/search", {"word": "Hero Classroom"}), (xcomic.BASE + "/title/main", None)]
    cases = json.loads(output.read_bytes())
    assert [(row["link"], row["reported_latest_chapter"]) for row in cases] == [
        ("/source/widest", "49.1"), ("/source/latest", "70"),
    ]
