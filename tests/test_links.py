from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from manga_finder.links import write_links_txt


class LinksTests(unittest.TestCase):
    def test_write_links_txt_exports_non_empty_links_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            input_path = Path(tmpdir) / "input.csv"
            output_path = Path(tmpdir) / "links.txt"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["matched_url"])
                writer.writeheader()
                writer.writerow({"matched_url": "https://example.com/a"})
                writer.writerow({"matched_url": ""})
                writer.writerow({"matched_url": "https://example.com/b"})

            written = write_links_txt(input_path, output_path)
            self.assertEqual(written, 2)
            self.assertEqual(output_path.read_text(encoding="utf-8"), "https://example.com/a\nhttps://example.com/b\n")

    def test_write_links_txt_can_dedupe(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            input_path = Path(tmpdir) / "input.csv"
            output_path = Path(tmpdir) / "links.txt"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["matched_url"])
                writer.writeheader()
                writer.writerow({"matched_url": "https://example.com/a"})
                writer.writerow({"matched_url": "https://example.com/a"})
                writer.writerow({"matched_url": "https://example.com/b"})

            written = write_links_txt(input_path, output_path, dedupe=True)
            self.assertEqual(written, 2)
            self.assertEqual(output_path.read_text(encoding="utf-8"), "https://example.com/a\nhttps://example.com/b\n")

    def test_write_links_txt_rejects_missing_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            input_path = Path(tmpdir) / "input.csv"
            output_path = Path(tmpdir) / "links.txt"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["other"])
                writer.writeheader()
                writer.writerow({"other": "value"})

            with self.assertRaises(ValueError):
                write_links_txt(input_path, output_path, column="matched_url")
