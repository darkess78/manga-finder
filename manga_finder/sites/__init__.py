from .base import SiteAdapter
from .mangadex import MangaDexAdapter
from .mangabuddy import MangaBuddyAdapter
from .mangahere import MangaHereAdapter
from .weebdex import WeebDexAdapter


def get_site_adapters(site_names: list[str] | None = None, delay_seconds: float = 0.5) -> list[SiteAdapter]:
    adapters: list[SiteAdapter] = [
        MangaDexAdapter(delay_seconds=delay_seconds),
        WeebDexAdapter(delay_seconds=delay_seconds),
        MangaHereAdapter(delay_seconds=delay_seconds),
        MangaBuddyAdapter(delay_seconds=delay_seconds),
    ]
    if not site_names:
        return adapters

    adapter_map = {adapter.name.lower(): adapter for adapter in adapters}
    wanted = {name.strip().lower() for name in site_names}
    unknown = sorted(wanted - adapter_map.keys())
    if unknown:
        raise ValueError(f"unknown site name(s): {', '.join(unknown)}")
    return [adapter_map[name.strip().lower()] for name in site_names]
