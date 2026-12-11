import gzip
import os
import sqlite3
import stat as file_stat
from collections import Counter
from contextlib import closing
from pathlib import Path

EXTENSIONS = {".cbz", ".zip", ".cbr", ".cb7", ".7z", ".pdf", ".epub", ".rar"}


def read_backup(path):
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    # Field numbers come from TachiyomiSY's Kotlin backup models.
    schema = descriptor_pb2.FileDescriptorProto(name="tachiyomi_sy.proto", syntax="proto2")
    field = descriptor_pb2.FieldDescriptorProto
    definitions = {
        "Chapter": [
            (1, "url", field.TYPE_STRING), (2, "name", field.TYPE_STRING),
            (3, "scanlator", field.TYPE_STRING), (4, "read", field.TYPE_BOOL),
            (5, "bookmark", field.TYPE_BOOL), (9, "number", field.TYPE_FLOAT),
        ],
        "Series": [
            (1, "source", field.TYPE_INT64), (2, "url", field.TYPE_STRING),
            (3, "title", field.TYPE_STRING), (5, "author", field.TYPE_STRING),
            (8, "status", field.TYPE_INT32), (16, "chapters", ".Chapter", "repeated"),
            (17, "categories", field.TYPE_INT64, "repeated"),
            (100, "favorite", field.TYPE_BOOL, "true"),
            (800, "custom_title", field.TYPE_STRING),
        ],
        "Category": [(1, "name", field.TYPE_STRING), (3, "id", field.TYPE_INT64)],
        "Source": [(1, "name", field.TYPE_STRING), (2, "id", field.TYPE_INT64)],
        "Backup": [
            (1, "series", ".Series", "repeated"),
            (2, "categories", ".Category", "repeated"),
            (101, "sources", ".Source", "repeated"),
        ],
    }
    for name, fields in definitions.items():
        message = schema.message_type.add(name=name)
        for position, key, kind, *options in fields:
            desc = message.field.add(name=key, number=position)
            desc.label = (
                field.LABEL_REPEATED if options == ["repeated"] else field.LABEL_OPTIONAL
            )
            if isinstance(kind, str):
                desc.type = field.TYPE_MESSAGE
                desc.type_name = kind
            else:
                desc.type = kind
            if options == ["true"]:
                desc.default_value = "true"
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    backup = message_factory.GetMessageClass(pool.FindMessageTypeByName("Backup"))()
    with gzip.open(path, "rb") as file:
        backup.ParseFromString(file.read())
    return backup


def catalog_backup(backup_path, target):
    backup = read_backup(backup_path)
    if target.exists():
        raise FileExistsError(target)
    sources = {item.id: item.name for item in backup.sources}
    categories = {item.id: item.name for item in backup.categories}
    by_source = Counter()
    by_category = Counter()
    read = 0
    with closing(sqlite3.connect(target)) as db, db:
        db.executescript("""
            CREATE TABLE series (
                id INTEGER PRIMARY KEY, source_id INTEGER, source TEXT, url TEXT,
                title TEXT, custom_title TEXT, author TEXT, favorite INTEGER, status INTEGER
            );
            CREATE TABLE series_categories (series_id INTEGER, category TEXT);
            CREATE TABLE chapters (
                series_id INTEGER, url TEXT, name TEXT, number REAL, scanlator TEXT,
                read INTEGER, bookmark INTEGER
            );
            CREATE INDEX chapters_series ON chapters(series_id);
        """)
        for index, item in enumerate(backup.series, start=1):
            source = sources.get(item.source, f"Unknown source {item.source}")
            db.execute("INSERT INTO series VALUES (?,?,?,?,?,?,?,?,?)",
                       (index, item.source, source, item.url, item.title, item.custom_title,
                        item.author, item.favorite, item.status))
            memberships = [categories.get(i, f"Unknown category {i}") for i in item.categories]
            db.executemany("INSERT INTO series_categories VALUES (?,?)",
                           [(index, category) for category in memberships or ["Default"]])
            db.executemany("INSERT INTO chapters VALUES (?,?,?,?,?,?,?)", (
                (index, ch.url, ch.name, ch.number if ch.HasField("number") else None,
                 ch.scanlator, ch.read, ch.bookmark)
                for ch in item.chapters
            ))
            if item.favorite:
                by_source[source] += 1
                by_category.update(memberships or ["Default"])
                read += sum(ch.read for ch in item.chapters)
        chapters = db.execute(
            "SELECT count(*) FROM chapters JOIN series ON series.id = chapters.series_id "
            "WHERE series.favorite=1"
        ).fetchone()[0]
    return {
        "backup_entries": len(backup.series), "favorites": sum(by_source.values()),
        "favorite_chapter_records": chapters, "favorite_chapters_marked_read": read,
        "by_source": by_source.most_common(), "by_category": by_category.most_common(),
    }


def catalog_archives(root, target, previous=None):
    root = root.resolve(strict=True)
    if target.exists():
        raise FileExistsError(target)
    with os.scandir(root) as top:
        top_titles = sum(entry.is_dir(follow_symlinks=False) for entry in top)
    by_extension = Counter()
    errors = []
    recovered = 0
    with closing(sqlite3.connect(target.resolve().as_uri(), uri=True)) as db, db:
        db.executescript("""
            CREATE TABLE archives (
                path TEXT PRIMARY KEY, folder TEXT, filename TEXT, extension TEXT,
                size INTEGER, modified_ns INTEGER
            ) WITHOUT ROWID;
            CREATE INDEX archives_size ON archives(size);
            CREATE INDEX archives_folder ON archives(folder);
        """)
        pending = [root]
        while pending:
            directory = pending.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if entry.is_dir(follow_symlinks=False) and not getattr(entry, "is_junction", lambda: False)():
                            pending.append(Path(entry.path))
                            continue
                        ext = Path(entry.name).suffix.lower()
                        if ext not in EXTENSIONS or not entry.is_file(follow_symlinks=False):
                            continue
                        metadata = entry.stat(follow_symlinks=False)
                        relative = Path(entry.path).relative_to(root)
                        folder = relative.parts[0] if len(relative.parts) > 1 else ""
                        db.execute("INSERT INTO archives VALUES (?,?,?,?,?,?)",
                                   (relative.as_posix(), folder, entry.name, ext,
                                    metadata.st_size, metadata.st_mtime_ns))
                        by_extension[ext] += 1
            except OSError as error:
                errors.append(error)
        if previous is not None:
            db.execute("ATTACH DATABASE ? AS prior", (previous.resolve().as_uri() + "?mode=ro",))
            missing = db.execute("""
                SELECT prior.archives.path FROM prior.archives
                LEFT JOIN main.archives USING (path) WHERE main.archives.path IS NULL
            """)
            current = None
            for (relative,) in missing.fetchall():
                if current is None:
                    current = {row[0].casefold() for row in db.execute("SELECT path FROM archives")}
                if relative.casefold() in current:
                    continue
                path = root / relative
                if not path.is_relative_to(root) or ".." in Path(relative).parts:
                    continue
                try:
                    if not path.resolve(strict=True).is_relative_to(root):
                        continue
                    metadata = path.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                except OSError as error:
                    errors.append(error)
                    continue
                if not file_stat.S_ISREG(metadata.st_mode) or path.suffix.lower() not in EXTENSIONS:
                    continue
                parts = path.relative_to(root).parts
                extension = path.suffix.lower()
                db.execute("INSERT INTO archives VALUES (?,?,?,?,?,?)",
                           (relative, parts[0] if len(parts) > 1 else "", path.name, extension,
                            metadata.st_size, metadata.st_mtime_ns))
                current.add(relative.casefold())
                recovered += 1
                by_extension[extension] += 1
        nonempty = db.execute("SELECT count(DISTINCT folder) FROM archives WHERE folder <> ''").fetchone()[0]
    return {
        "root": str(root), "top_level_folders": top_titles, "folders_with_archives": nonempty,
        "archive_count": sum(by_extension.values()), "by_extension": by_extension,
        "read_errors": len(errors), "paths_recovered_from_previous_inventory": recovered,
    }
