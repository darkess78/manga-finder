from hashlib import sha256
from zipfile import ZipFile

from manga_finder.library.archive_quality import compare_archive


def test_archive_with_correct_count_and_wrong_page_is_reported(tmp_path):
    filename = "chapter.cbz"
    with ZipFile(tmp_path / filename, "w") as archive:
        archive.writestr("10.webp", b"last page")
        archive.writestr("1.webp", b"opening page")
        archive.writestr("2.webp", b"page from the next chapter")
        archive.writestr("ComicInfo.xml", "<ComicInfo />")
    case = {
        "archive": filename,
        "source": "https://example.com/chapter/12",
        "page_sha256": [sha256(page).hexdigest() for page in (b"opening page", b"second page", b"last page")],
    }

    result = compare_archive(tmp_path, case)

    assert result["outcome"] == "page_bytes_differ"
    assert result["archive_pages"] == result["expected_pages"] == 3
    assert result["different_positions"] == [2]
