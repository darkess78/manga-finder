from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .models import MangaInput


_TITLE_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("attack on titan", "shingeki no kyojin"),
    ("demon slayer", "kimetsu no yaiba", "kimetsu no yaiba demon slayer"),
    ("my hero academia", "boku no hero academia"),
    ("dr stone", "doctor stone", "dr. stone"),
    ("only i level up", "solo leveling", "na honjaman level up"),
    ("komi cant communicate", "komi san wa comyushou desu", "komi san wa komyushou desu"),
    ("oshi no ko", "my star"),
    ("omniscient reader", "omniscient reader's viewpoint", "omniscient readers viewpoint"),
    ("the frozen player returns", "return of the frozen player"),
)

_SUSPICIOUS_QUALIFIERS = {
    "doujinshi",
    "dj",
    "anthology",
    "fan",
    "colored",
    "colour",
    "color",
    "webcomic",
    "spinoff",
    "spin",
    "side",
    "oneshot",
    "special",
}

_HARD_QUALIFIER_PENALTIES = {
    "doujinshi": 28.0,
    "dj": 28.0,
    "anthology": 24.0,
    "webcomic": 14.0,
    "fan": 12.0,
    "colored": 12.0,
    "colour": 12.0,
    "color": 12.0,
    "spinoff": 14.0,
    "spin": 8.0,
    "side": 8.0,
    "oneshot": 14.0,
    "special": 8.0,
}

_STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "to", "in", "on", "for", "no", "wa",
    "ga", "wo", "ni", "de", "san",
}

_GENERIC_TITLE_TOKENS = {
    "adventure", "another", "became", "become", "big", "boss", "boy", "cant", "class",
    "demon", "doing", "family", "final", "friend", "from", "game", "get", "girl", "hero",
    "heavenly", "isekai", "just", "life", "live", "lord", "man", "more", "my", "normal",
    "nothing", "player", "quiet", "ranker", "reader", "return", "returns", "scary", "shot",
    "stronger", "targeted", "viewpoint", "want", "wants", "wife", "years", "ago",
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = text.replace("&", " and ")
    text = text.replace("'", "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _canonical_title_forms(text: str) -> set[str]:
    normalized = _normalize(text)
    if not normalized:
        return set()

    forms = {normalized}
    for aliases in _TITLE_ALIAS_GROUPS:
        alias_set = {_normalize(alias) for alias in aliases}
        if normalized in alias_set:
            forms.update(alias_set)
    return forms


def exact_title_key(text: str) -> str:
    """Key for an exact title match, preserving letters outside the Latin alphabet."""
    normalized = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(character for character in normalized if character.isalnum())


def author_key(text: str) -> str:
    key = exact_title_key(text)
    return "" if key in {"unknown", "updating", "na", "none", "notavailable"} else key


def verified_title_keys(text: str) -> set[str]:
    """Exact spellings and aliases maintained in the project's title table."""
    key = exact_title_key(text)
    keys = {key} if key else set()
    for group in _TITLE_ALIAS_GROUPS:
        aliases = {exact_title_key(title) for title in group}
        if key in aliases:
            keys.update(aliases)
    return keys


def _search_safe_variant(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("&", " and ")
    text = re.sub(r"[^A-Za-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def title_search_variants(title: str) -> list[str]:
    raw = (title or "").strip()
    if not raw:
        return []

    variants = [raw]

    simplified = re.sub(r'["“”‘’]+', '', raw)
    simplified = re.sub(r'\s*[,;:~]+\s*', ' ', simplified)
    simplified = re.sub(r'\s+', ' ', simplified).strip()
    if simplified and simplified not in variants:
        variants.append(simplified)

    parenthetical_stripped = re.sub(r"\s*\([^)]*\)", " ", raw)
    parenthetical_stripped = re.sub(r"\s+", " ", parenthetical_stripped).strip()
    if parenthetical_stripped and parenthetical_stripped not in variants:
        variants.append(parenthetical_stripped)

    for segment in _title_segments(raw)[1:]:
        if segment and segment not in variants:
            variants.append(segment)

    search_safe = _search_safe_variant(raw)
    if search_safe and search_safe.lower() not in {variant.lower() for variant in variants}:
        variants.append(search_safe)

    for form in sorted(_canonical_title_forms(raw)):
        pretty = " ".join(part.capitalize() if part not in {"no", "wa"} else part for part in form.split())
        if pretty and pretty.lower() not in {variant.lower() for variant in variants}:
            variants.append(pretty)

    deduped: list[str] = []
    seen: set[str] = set()
    for variant in variants:
        key = variant.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(variant)
    return deduped


def _token_set(text: str) -> set[str]:
    return {token for token in _normalize(text).split() if token and token not in _STOPWORDS}


def _distinctive_tokens(text: str) -> set[str]:
    tokens = _token_set(text)
    return {
        token
        for token in tokens
        if len(token) >= 4 and token not in _GENERIC_TITLE_TOKENS and token not in _SUSPICIOUS_QUALIFIERS
    }


def score_text_similarity(left: str, right: str) -> float:
    left_forms = _canonical_title_forms(left) or {_normalize(left)}
    right_forms = _canonical_title_forms(right) or {_normalize(right)}
    best = 0.0

    for left_n in left_forms:
        for right_n in right_forms:
            if not left_n or not right_n:
                continue
            ratio = SequenceMatcher(None, left_n, right_n).ratio()
            l_tokens = set(left_n.split())
            r_tokens = set(right_n.split())
            overlap = len(l_tokens & r_tokens) / max(len(l_tokens | r_tokens), 1)
            contained_bonus = 0.1 if left_n in right_n or right_n in left_n else 0.0
            score = ((ratio * 0.6) + (overlap * 0.3) + contained_bonus) * 100
            if left_n == right_n:
                score = max(score, 100.0)
            best = max(best, score)
    return round(best, 2)


def _title_segments(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    segments = [text]
    for splitter in [':', '~', ',']:
        for part in (segment.strip() for segment in text.split(splitter)):
            if part and part not in segments:
                segments.append(part)
    return segments


def _candidate_penalty(query_title: str, candidate_title: str) -> float:
    query_tokens = _token_set(query_title)
    candidate_tokens = _token_set(candidate_title)
    penalty = 0.0
    alias_equivalent = bool(_canonical_title_forms(query_title) & _canonical_title_forms(candidate_title))

    suspicious = candidate_tokens & _SUSPICIOUS_QUALIFIERS
    if suspicious and not (query_tokens & suspicious):
        penalty += sum(_HARD_QUALIFIER_PENALTIES.get(token, 8.0) for token in suspicious)

    extra_tokens = candidate_tokens - query_tokens
    extra_tokens -= _SUSPICIOUS_QUALIFIERS
    if len(extra_tokens) >= 4:
        penalty += min(18.0, len(extra_tokens) * 2.5)

    overlap_tokens = query_tokens & candidate_tokens
    query_distinctive = _distinctive_tokens(query_title)
    candidate_distinctive = _distinctive_tokens(candidate_title)
    missing_distinctive = query_distinctive - candidate_tokens
    distinctive_overlap = query_distinctive & candidate_tokens

    if query_distinctive and not alias_equivalent:
        distinctive_coverage = len(distinctive_overlap) / len(query_distinctive)
        if distinctive_coverage < 0.34:
            penalty += 12.0
        elif distinctive_coverage < 0.5:
            penalty += 6.0
        if len(missing_distinctive) >= 2:
            penalty += min(10.0, len(missing_distinctive) * 2.5)

    if not alias_equivalent:
        if len(overlap_tokens) <= 1 and len(query_tokens) >= 3 and len(candidate_tokens) >= 3:
            penalty += 10.0
        elif len(overlap_tokens) <= 2 and query_distinctive and candidate_distinctive and not (query_distinctive & candidate_distinctive):
            penalty += 8.0

    if query_tokens and candidate_tokens and not overlap_tokens:
        if score_text_similarity(query_title, candidate_title) < 70:
            penalty += 12.0

    return penalty


def title_confidence(candidate: str, target: str) -> int:
    """Return 0‑100 confidence for a fuzzy title match.

    The score is a weighted combination of:
    * Levenshtein ratio (normalized 0‑1)
    * Alias overlap (1 if canonical, 0 otherwise)
    * Length similarity penalty
    * Case‑insensitive exact‑match bonus
    """
    # Normalized ratio
    ratio = SequenceMatcher(None, candidate.lower(), target.lower()).ratio()
    # Alias check (simple example – expand as needed)
    alias_bonus = 1.0 if target.lower() in candidate.lower() else 0.0
    # Length similarity penalty (difference in length)
    length_penalty = max(0.0, 1.0 - abs(len(candidate) - len(target)) / max(len(candidate), len(target)))
    # Weighted sum
    score = (ratio * 0.5) + (alias_bonus * 0.2) + (length_penalty * 0.3)
    return int(score * 100)

def score_title_match(query: MangaInput, candidate_title: str) -> float:
    scores = [score_text_similarity(query.title, candidate_title)]
    for query_part in _title_segments(query.title):
        query_norm = _normalize(query_part)
        if len(query_norm.split()) < 2:
            continue
        for candidate_part in _title_segments(candidate_title):
            if query_part == query.title and candidate_part == candidate_title:
                continue
            candidate_norm = _normalize(candidate_part)
            if not (candidate_norm.startswith(query_norm) or query_norm.startswith(candidate_norm)):
                continue
            scores.append(score_text_similarity(query_part, candidate_part) * 0.98)

    score = max(scores)
    score -= _candidate_penalty(query.title, candidate_title)
    return round(max(score, 0.0), 2)


def score_person_match(query_people: str, candidate_people: str) -> float:
    return round(score_text_similarity(query_people, candidate_people), 2)
