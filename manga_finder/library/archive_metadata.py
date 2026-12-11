import sqlite3
import time
import zipfile
from collections import Counter
from contextlib import closing
from pathlib import PureWindowsPath
from xml.etree import ElementTree

from .archive_matching import archive_number, chapter_key


def read_comicinfo_chapter(path):
    with zipfile.ZipFile(path) as archive:
        entries = [entry for entry in archive.infolist()
                   if not entry.is_dir() and PureWindowsPath(entry.filename).name.casefold() == "comicinfo.xml"]
        if len(entries) != 1 or entries[0].file_size > 128 * 1024:
            return None
        with archive.open(entries[0]) as xml_file:
            document = ElementTree.fromstring(xml_file.read(128 * 1024 + 1))
    return chapter_key(document.findtext("Number")) if document.tag == "ComicInfo" else None


def resolve_archive_chapters(index, archive_root):
    stats = Counter()
    checked = []
    with closing(sqlite3.connect(index)) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS archive_chapter_metadata (
                path TEXT PRIMARY KEY, size INTEGER NOT NULL, modified_ns INTEGER NOT NULL, chapter TEXT
            )
        """)
        rows = db.execute("""
            SELECT a.path,a.filename,a.size,a.modified_ns FROM archives a
            LEFT JOIN archive_chapter_metadata m
              ON a.path=m.path AND a.size=m.size AND a.modified_ns=m.modified_ns
            WHERE a.size>0 AND a.extension IN ('.cbz','.zip') AND m.path IS NULL
        """)
        for relative, filename, size, modified in rows:
            if archive_number(filename) is not None:
                continue
            windows_path = PureWindowsPath(relative)
            if windows_path.drive or windows_path.root or ".." in windows_path.parts:
                stats["invalid_path"] += 1
                continue
            archive = archive_root.joinpath(*windows_path.parts)
            try:
                before = archive.stat()
                if (before.st_size, before.st_mtime_ns) != (size, modified):
                    stats["changed"] += 1
                    continue
                number = read_comicinfo_chapter(archive)
                after = archive.stat()
                if (after.st_size, after.st_mtime_ns) != (size, modified):
                    stats["changed"] += 1
                    continue
                checked.append((relative, size, modified, number))
                stats["resolved" if number is not None else "no_number_in_metadata"] += 1
            except (OSError, zipfile.BadZipFile, ElementTree.ParseError, RuntimeError, NotImplementedError):
                stats["unreadable"] += 1
            time.sleep(0.025)
        with db:
            db.executemany("INSERT OR REPLACE INTO archive_chapter_metadata VALUES (?,?,?,?)", checked)
    return dict(stats)
