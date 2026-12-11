from __future__ import annotations

from .wordpress_manga import WordPressMangaAdapter


class LHTranslationAdapter(WordPressMangaAdapter):
    name = "LHTranslation"
    base_url = "https://lhtranslation.net"
    chapter_ajax_methods = ("POST", "GET")
