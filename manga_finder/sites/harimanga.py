from __future__ import annotations

from .wordpress_manga import WordPressMangaAdapter


class HariMangaAdapter(WordPressMangaAdapter):
    name = "HariManga"
    base_url = "https://harimanga.me"
