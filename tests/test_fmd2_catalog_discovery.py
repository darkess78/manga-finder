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
