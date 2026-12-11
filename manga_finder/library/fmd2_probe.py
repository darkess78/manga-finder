import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path


WRappER = r'''

if type(GetInfo) == "function" then
  local coverage_original = GetInfo
  local function coverage_text(value)
    return tostring(value or ""):gsub("[\t\r\n]", " ")
  end
  function GetInfo(...)
    local ok, result = pcall(coverage_original, ...)
    local link = tostring(URL or "")
    local hash = 0
    for i = 1, #link do hash = (hash * 131 + link:byte(i)) % 2147483647 end
    local filename = "probe_results/" .. tostring(MODULE.ID) .. "-" .. tostring(hash) .. ".txt"
    local file = io.open(filename, "w")
    local info = MANGAINFO
    if file then
      file:write(coverage_text(MODULE.ID), "\t", coverage_text(link), "\t",
        coverage_text(info.Title), "\t", coverage_text(info.Authors), "\t",
        coverage_text(info.Status), "\t", ok and coverage_text(result) or "error", "\t",
        coverage_text(info.AltTitles), "\n")
      for i = 0, info.ChapterLinks.Count - 1 do
        file:write(coverage_text(info.ChapterLinks[i]), "\t",
          coverage_text(info.ChapterNames[i]), "\n")
      end
      file:close()
    end
    info.ChapterLinks.Clear()
    info.ChapterNames.Clear()
    if not ok then error(result) end
    return result
  end
end
'''


def stage(cases_path, app, root):
    cases = json.loads(cases_path.read_text(encoding="utf-8-sig"))
    root.mkdir()
    (root / "probe_results").mkdir()
    for name in ("lua", "languages", "images"):
        shutil.copytree(app / name, root / name)
    for path in app.iterdir():
        if path.suffix in (".exe", ".dll") or path.name == "config.json":
            shutil.copy2(path, root / path.name)
    userdata = root / "userdata"
    userdata.mkdir()
    shutil.copy2(app / "userdata/modules.json", userdata / "modules.json")
    codecs = set()
    for row in cases:
        filename = row["file"]
        if Path(filename).name != filename or not filename.endswith(".lua"):
            raise RuntimeError("Invalid FMD2 adapter filename")
        codecs.add(filename)
    for name in codecs:
        path = root / "lua/modules" / name
        with path.open("a", encoding="utf-8") as file:
            file.write(WRappER)
    original = app / "userdata"
    settings = json.loads((original / "settings.json").read_text(encoding="utf-8-sig"))
    settings["general"].update(OneInstanceOnly=False, MinimizeOnStart=True)
    settings["update"].update(
        AutoCheckLatestVersion=False, AutoCheckFavStartup=True,
        AutoCheckFavInterval=False, AutoCheckFavAutoDownload=False,
        AutoCheckFavAutoRemoveCompletedManga=False,
    )
    settings["connections"].update(MaxFavoriteThreads=3, Retry=0, ConnectionTimeout=10)
    settings["logger"].update(Enabled=True, LogFileName=str(root / "catalog-probe.log"))
    (userdata / "settings.json").write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
    source = original / "favorites.db"
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        schema = db.execute("SELECT sql FROM sqlite_master WHERE name='favorites'").fetchone()[0]
    with closing(sqlite3.connect(userdata / "favorites.db")) as db, db:
        db.execute(schema)
        for index, item in enumerate(cases):
            row_id = (item["module"] + item["link"]).lower()
            db.execute("""
                INSERT OR IGNORE INTO favorites
                    (id,"order",enabled,moduleid,link,title,status,currentchapter,downloadedchapterlist,
                     saveto,dateadded,datelastchecked,datelastupdated)
                VALUES (?,?,1,?,?,?,'','0','',?,'2026-12-11','2026-12-11','2026-12-11')
            """, (row_id, index, item["module"], item["link"], item["title"], str(root)))
    shutil.copy2(cases_path, root / "cases.json")
    print(f"Staged {len(cases)} title/source probes across {len(codecs)} FMD2 adapters.")


def export(root, output):
    cases = json.loads((root / "cases.json").read_text(encoding="utf-8-sig"))
    rows = []
    for path in (root / "probe_results").glob("*.txt"):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines:
            continue
        fields = lines[0].split("\t")
        if len(fields) not in (6, 7):
            continue
        module, link, title, author, status, result, *alternate_titles = fields
        chapters = [line.split("\t", 1) for line in lines[1:] if "\t" in line]
        rows.append(dict(module=module, link=link, title=title, author=author,
                         alternate_titles=alternate_titles[0] if alternate_titles else "",
                         site_status=status, result=result, chapters=chapters))
    output.write_text(json.dumps({"cases": cases, "results": rows}, ensure_ascii=False), encoding="utf-8")
    print(f"Captured {len(rows)} of {len(cases)} title/source observations.")
