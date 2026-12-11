import json
import sqlite3
from contextlib import closing

from manga_finder.library import discovery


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
