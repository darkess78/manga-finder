import re

from .asurascans import AsuraScansAdapter
from .base import SiteAdapter
from .flamecomics import FlameComicsAdapter
from .gdscans import GDScansAdapter
from .harimanga import HariMangaAdapter
from .lhtranslation import LHTranslationAdapter
from .mangadex import MangaDexAdapter
from .mangabuddy import MangaBuddyAdapter
from .mangahere import MangaHereAdapter
from .rizzfables import RizzFablesAdapter
from .webtoons import WebtoonsAdapter
from .weebdex import WeebDexAdapter


def _site_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").strip().lower())


def get_site_adapters(site_names: list[str] | None = None, delay_seconds: float = 0.5) -> list[SiteAdapter]:
    adapters: list[SiteAdapter] = [
        MangaDexAdapter(delay_seconds=delay_seconds),
        WeebDexAdapter(delay_seconds=delay_seconds),
        AsuraScansAdapter(delay_seconds=delay_seconds),
        LHTranslationAdapter(delay_seconds=delay_seconds),
        GDScansAdapter(delay_seconds=delay_seconds),
        RizzFablesAdapter(delay_seconds=delay_seconds),
        WebtoonsAdapter(delay_seconds=delay_seconds),
        FlameComicsAdapter(delay_seconds=delay_seconds),
        HariMangaAdapter(delay_seconds=delay_seconds),
        MangaHereAdapter(delay_seconds=delay_seconds),
        MangaBuddyAdapter(delay_seconds=delay_seconds),
    ]
    if not site_names:
        return adapters

    adapter_map: dict[str, SiteAdapter] = {}
    for adapter in adapters:
        adapter_map[adapter.name.lower()] = adapter
        adapter_map[_site_key(adapter.name)] = adapter

    wanted = {_site_key(name) for name in site_names}
    unknown = sorted(wanted - adapter_map.keys())
    if unknown:
        raise ValueError(f"unknown site name(s): {', '.join(unknown)}")
    return [adapter_map[_site_key(name)] for name in site_names]
