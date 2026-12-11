import json
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path, PureWindowsPath

from .archive_matching import normalized_key


FILES = ("downloads.db", "downloadedchapters.db", "favorites.db")


def lines(values):
    return "\r\n".join(values) + ("\r\n" if values else "")


def download_route(module, series, chapter):
    return module, normalized_key(module, series), normalized_key(module, chapter, chapter=True)


def release_dormant_routes(db, requested, protected=()):
    """Free exact routes for replacement in the caller's queue transaction."""
    blocked = set()
    candidates = []
    rows = db.execute("SELECT * FROM downloads")
    rows.row_factory = sqlite3.Row
    for row in rows:
        links = row["chapterslinks"].splitlines()
        titles = row["chaptersnames"].splitlines()
        flags = row["chaptersstatus"].splitlines()
        flags.extend(["P"] * (len(links) - len(flags)))
        routes = [download_route(row["moduleid"], row["link"], link) for link in links]
        matches = requested.intersection(routes)
        if not matches:
            continue
        if (row["taskstatus"] not in (0, 6, 7) or row["id"] in protected
                or len(links) != len(titles) or len(links) != len(flags)):
            blocked.update(matches)
            continue
        blocked.update(route for route, flag in zip(routes, flags) if route in matches and flag == "D")
        candidates.append((row, links, titles, flags, routes))
    released = set()
    for row, links, titles, flags, routes in candidates:
        keep = [i for i, route in enumerate(routes) if route not in requested or route in blocked]
        if len(keep) == len(routes):
            continue
        db.execute("""CREATE TABLE IF NOT EXISTS dormant_download_backups (
                       task INTEGER PRIMARY KEY, original_row TEXT NOT NULL)""")
        db.execute("INSERT OR IGNORE INTO dormant_download_backups VALUES (?, ?)",
                   (row["id"], json.dumps(dict(row), ensure_ascii=False)))
        released.update(requested.intersection(routes) - blocked)
        if not keep:
            db.execute("DELETE FROM downloads WHERE id=?", (row["id"],))
            continue
        retained_flags = [flags[i] for i in keep]
        complete = all(flag == "D" for flag in retained_flags)
        finished = len(keep) if complete else 0
        db.execute("""UPDATE downloads SET taskstatus=?, status=?, chapterptr=?, numberofpages=0,
                      currentpage=0, progress='', pagelinks='', pagecontainerlinks='', filenames='',
                      chapterslinks=?, chaptersnames=?, chaptersstatus=? WHERE id=?""",
                   (4 if complete else 0, f"[{finished}/{len(keep)}] {'Finished' if complete else 'Stopped'}",
                    finished, lines([links[i] for i in keep]), lines([titles[i] for i in keep]),
                    lines(retained_flags), row["id"]))
    return released


def merge_lines(current, verified):
    values = {item.casefold(): item for item in current.splitlines() if item}
    for item in verified:
        values.setdefault(item.casefold(), item)
    return lines(list(values.values()))


def apply_archived_flags(db, corrections):
    changed = 0
    marked = 0
    for item in corrections:
        row = db.execute(
            "SELECT taskstatus,chapterslinks,chaptersstatus FROM downloads WHERE id=?",
            (item["id"],),
        ).fetchone()
        if row is None or row[0] not in (0, 7) or row[1].splitlines() != item["expected"]:
            raise RuntimeError(f"Queue row {item['id']} changed since the read-only comparison")
        flags = row[2].splitlines()
        flags.extend(["P"] * (len(item["expected"]) - len(flags)))
        if len(flags) != len(item["expected"]):
            raise RuntimeError(f"Queue row {item['id']} has inconsistent chapter flags")
        verified = set(item["skip"])
        for index, chapter in enumerate(item["expected"]):
            if chapter in verified and flags[index] != "D":
                flags[index] = "D"
                marked += 1
        db.execute("UPDATE downloads SET chaptersstatus=? WHERE id=?", (lines(flags), item["id"]))
        changed += 1
    return changed, marked


def add_paused_tasks(db, tasks, download_root, *, recheck_dormant=False):
    next_order = db.execute('SELECT COALESCE(max("order"), -1) + 1 FROM downloads').fetchone()[0]
    date = datetime.now().isoformat(sep=" ", timespec="milliseconds")
    released = set()
    if recheck_dormant:
        routes = {download_route(task["module"], task["link"], chapter)
                  for task in tasks for chapter, filename in task["chapters"]
                  if not (download_root / task["folder"] / (filename + ".cbz")).exists()}
        released = release_dormant_routes(db, routes)
    occupied = set()
    for module, link, chapter_links in db.execute(
        "SELECT moduleid,link,chapterslinks FROM downloads WHERE taskstatus<>4"
    ):
        occupied.update(download_route(module, link, chapter) for chapter in chapter_links.splitlines())
    total = 0
    inserted = 0
    queued = []
    for task in tasks:
        folder = PureWindowsPath(task["folder"])
        if (not is_component(folder) or folder.is_reserved()):
            raise RuntimeError("Invalid folder in the paused queue plan")
        dest = download_root / folder.name
        if not dest.is_relative_to(download_root) or dest == download_root:
            raise RuntimeError("Invalid folder in the paused queue plan")
        episodes = []
        names = []
        for chapter, filename in task["chapters"]:
            if not is_component(PureWindowsPath(filename)):
                raise RuntimeError("Invalid chapter filename in the paused queue plan")
            key = download_route(task["module"], task["link"], chapter)
            if key in occupied or (dest / (filename + ".cbz")).exists():
                continue
            occupied.add(key)
            released.discard(key)
            episodes.append(chapter)
            names.append(filename)
        if not episodes:
            continue
        db.execute("""
            INSERT INTO downloads (
                enabled,"order",taskstatus,chapterptr,numberofpages,currentpage,moduleid,link,
                title,status,progress,saveto,dateadded,datelastdownloaded,chapterslinks,chaptersnames,
                pagelinks,pagecontainerlinks,filenames,customfilenames,chaptersstatus
            ) VALUES (1,?,0,0,0,0,?,?,?,?,'',?,?,?, ?,?, '','','','','')
        """, (next_order, task["module"], task["link"], task["title"],
              f"[0/{len(episodes)}] Stopped", str(dest), date, date, lines(episodes), lines(names)))
        inserted += 1
        total += len(episodes)
        next_order += 1
        queued.append({"module": task["module"], "link": task["link"], "chapters": episodes})
    if released:
        raise RuntimeError("A dormant chapter would be removed without its replacement")
    return inserted, total, queued


def is_component(path):
    return len(path.parts) == 1 and path.name not in ("", ".", "..") and not path.drive


def update_history(db, entries):
    counts = 0
    for item in entries:
        key = (item["module"] + item["link"]).lower()
        result = db.execute("SELECT chapters FROM downloadedchapters WHERE id=?", (key,)).fetchone()
        previous = result[0] if result else ""
        merged = merge_lines(previous, item["chapters"])
        if set(previous.splitlines()) != set(merged.splitlines()):
            db.execute("""
                INSERT INTO downloadedchapters (id,chapters) VALUES (?,?)
                ON CONFLICT(id) DO UPDATE SET chapters=excluded.chapters
            """, (key, merged))
            counts += 1
    return counts


def update_favorites(db, entries):
    changed = set()
    for item in entries:
        rows = list(db.execute("""
            SELECT id,downloadedchapterlist FROM favorites WHERE moduleid=? AND lower(link)=?
        """, (item["module"], item["link"].lower())))
        for row_id, previous in rows:
            merged = merge_lines(previous or "", item["chapters"])
            if set((previous or "").splitlines()) != set(merged.splitlines()):
                db.execute("UPDATE favorites SET downloadedchapterlist=? WHERE id=?", (merged, row_id))
                changed.add(row_id)
    return len(changed)


def prepare_copy(original, stage, plan, download_root):
    for name in FILES:
        if any((original / (name + suffix)).exists() for suffix in ("-journal", "-wal", "-shm")):
            raise RuntimeError(f"FMD2's database still has an open SQLite sidecar: {name}")
        shutil.copy2(original / name, stage / name)
    with closing(sqlite3.connect(stage / "downloads.db")) as db, db:
        prior = db.execute("SELECT count(*) FROM downloads").fetchone()[0]
        if db.execute("SELECT 1 FROM downloads WHERE taskstatus IN (1,2,3,5) LIMIT 1").fetchone():
            raise RuntimeError("There are FMD2 tasks waiting, preparing, downloading or packing")
        changes, marked = apply_archived_flags(db, plan["existing_tasks"])
        recheck = plan.get("recheck_dormant", False)
        inserted, chapters, staged_links = add_paused_tasks(
            db, plan["new_tasks"], download_root, recheck_dormant=recheck,
        )
        after = db.execute("SELECT count(*) FROM downloads").fetchone()[0]
        if not recheck:
            assert after == prior + inserted
    # FMD2 also records a chapter in these lists when its normal UI queues it.
    # Archive proof stays in the comparison plan rather than being inferred from these lists.
    known = plan["known_archives"] + staged_links
    with closing(sqlite3.connect(stage / "downloadedchapters.db")) as db, db:
        history = update_history(db, known)
    with closing(sqlite3.connect(stage / "favorites.db")) as db, db:
        favorites = update_favorites(db, known)
    for name in FILES:
        with closing(sqlite3.connect(stage / name)) as db:
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise RuntimeError(f"Integrity check failed: {name}")
    return {
        "prior_download_tasks": prior, "download_tasks": after, "corrected_existing_tasks": changes,
        "existing_chapters_marked_as_present": marked, "history_rows_updated": history,
        "favorite_rows_updated": favorites, "paused_tasks_added": inserted,
        "paused_chapters_added": chapters,
    }


def apply(plan, original, backup, download_root, *, dry_run=True):
    backup.mkdir()
    stage = backup / "staged"
    stage.mkdir()
    stats = prepare_copy(original, stage, plan, download_root)
    if not dry_run:
        for name in FILES:
            shutil.copy2(original / name, backup / name)
        replaced = []
        try:
            for name in FILES:
                os.replace(stage / name, original / name)
                replaced.append(name)
        except OSError:
            for name in reversed(replaced):
                shutil.copy2(backup / name, stage / name)
                os.replace(stage / name, original / name)
            raise
    print(json.dumps(dict(stats, backup=str(backup), dry_run=dry_run)))
