import re
from hashlib import file_digest
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .catalogs import save


IMAGE_SUFFIXES = {".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp"}


def page_order(name):
    return tuple(int(part) if part.isdecimal() else part.casefold() for part in re.split(r"([0-9]+)", name))


def compare_archive(root, case):
    result = {"archive": case["archive"], "source": case["source"]}
    expected = case["page_sha256"]
    if not isinstance(expected, list) or not expected or any(
        not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest) for digest in expected
    ):
        return {**result, "outcome": "invalid_page_manifest"}

    relative = Path(case["archive"])
    archive_path = (root / relative).resolve()
    if relative.is_absolute() or not archive_path.is_relative_to(root) or relative.suffix.casefold() != ".cbz":
        return {**result, "outcome": "invalid_archive_path"}

    try:
        before = archive_path.stat()
        with ZipFile(archive_path) as archive:
            pages = sorted(
                (entry for entry in archive.infolist()
                 if not entry.is_dir() and Path(entry.filename).suffix.casefold() in IMAGE_SUFFIXES),
                key=lambda entry: page_order(entry.filename),
            )
            actual = []
            for page in pages:
                with archive.open(page) as data:
                    actual.append(file_digest(data, "sha256").hexdigest())
        after = archive_path.stat()
    except FileNotFoundError:
        return {**result, "outcome": "archive_missing"}
    except (OSError, BadZipFile, RuntimeError, NotImplementedError) as error:
        return {**result, "outcome": "archive_unreadable", "error": str(error)}

    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        return {**result, "outcome": "archive_changed_during_check"}

    differences = [number for number, (source, stored) in enumerate(zip(expected, actual), 1)
                   if source.casefold() != stored]
    return {
        **result,
        "outcome": "exact_page_match" if not differences and len(expected) == len(actual) else "page_bytes_differ",
        "expected_pages": len(expected),
        "archive_pages": len(actual),
        "different_positions": differences,
    }


def audit(cases, root, output):
    root = root.resolve(strict=True)
    results = [compare_archive(root, case) for case in cases]
    save(output, results)
    return len(results)
