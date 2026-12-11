from __future__ import annotations

from .wordpress_manga import WordPressMangaAdapter


class GDScansAdapter(WordPressMangaAdapter):
    name = "GDScans"
    base_url = "https://gdscans.com"
    chapter_ajax_methods = ("POST", "GET")
