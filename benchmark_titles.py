from __future__ import annotations

import argparse

from manga_finder.models import MangaInput
from manga_finder.matching import score_title_match
from manga_finder.sites.mangabuddy import MangaBuddyAdapter
from manga_finder.sites.mangadex import MangaDexAdapter


MATCH_CASES = [
    ("Shingeki no Kyojin", "Attack on Titan"),
    ("Kimetsu no Yaiba", "Demon Slayer"),
    ("Boku no Hero Academia", "My Hero Academia"),
    ("Doctor Stone", "Dr. Stone"),
    ("Solo Leveling", "Only I Level Up"),
    ("Komi-san wa, Comyushou desu.", "Komi Can't Communicate"),
]

FALSE_POSITIVE_CASES = [
    ("One Punch Man", "One Punch-Man - One-Hurricane (Doujinshi)"),
    ("One Punch Man", "GO One Punch-man Dj - Hontou Wa Chome-chome Na Sensei"),
    ("Attack on Titan", "Attack on Titan Anthology"),
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run curated title-matching and adapter spot checks")
    parser.add_argument("--delay", type=float, default=0.0, help="Per-request delay for live site spot checks")
    return parser


def run(delay: float = 0.0) -> None:
    print("== Alias/transliteration title scores ==")
    for query, candidate in MATCH_CASES:
        score = score_title_match(MangaInput(query), candidate)
        print(f"{query!r} -> {candidate!r}: {score}")

    print("\n== False-positive rejection scores ==")
    for query, candidate in FALSE_POSITIVE_CASES:
        score = score_title_match(MangaInput(query), candidate)
        print(f"{query!r} -> {candidate!r}: {score}")

    print("\n== MangaBuddy spot checks ==")
    adapter = MangaBuddyAdapter(delay_seconds=delay)
    for title in ["One Punch Man", "Shingeki no Kyojin", "Kimetsu no Yaiba"]:
        result = adapter.scan(MangaInput(title))
        print(
            f"{title!r}: matched={result.matched_title!r} conf={result.match_confidence} "
            f"label={result.confidence_label} coverage={result.coverage_status} "
            f"chapters={result.chapter_count} max={result.max_chapter} notes={result.notes}"
        )

    print("\n== Split-chapter honesty spot check ==")
    split_title = (
        "Zatsuyougakari Ken Shien Jutsushi wa Party Tsuihou ni Akogareru: "
        "Seken wa Tsuihou Boom nanoni, Ore o Kadai Hyouka Suru Party Member-tachi ga Kesshite Tebanasou to shitekurenai"
    )
    split_result = MangaDexAdapter(delay_seconds=delay).scan(MangaInput(split_title))
    print(
        f"{split_title!r}: matched={split_result.matched_title!r} conf={split_result.match_confidence} "
        f"label={split_result.confidence_label} coverage={split_result.coverage_status} "
        f"chapters={split_result.chapter_count} max={split_result.max_chapter} notes={split_result.notes}"
    )


if __name__ == "__main__":
    args = build_parser().parse_args()
    run(delay=args.delay)
