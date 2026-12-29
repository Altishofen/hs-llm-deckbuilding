"""Deck code encode/decode utilities for Project A4 (Role 2 — Validator & Tools).

Wraps `hearthstone.deckstrings` to convert between Blizzard deckstring codes and
the project's JSON deck representation (`docs/FORMATS.md`).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from hearthstone.deckstrings import Deck, FormatType

ROOT = Path(__file__).resolve().parent.parent
CARDS_PATH = ROOT / "data" / "cards.json"
RAW_COLLECTIBLE_PATH = ROOT / "data" / "raw" / "cards.collectible.json"
RAW_ALL_PATH = ROOT / "data" / "raw" / "cards.json"

HERO_DBF_IDS: dict[str, int] = {
    "DEATHKNIGHT": 78065,
    "DEMONHUNTER": 56550,
    "DRUID": 274,
    "HUNTER": 31,
    "MAGE": 637,
    "PALADIN": 671,
    "PRIEST": 813,
    "ROGUE": 930,
    "SHAMAN": 1066,
    "WARLOCK": 893,
    "WARRIOR": 7,
}

DBF_TO_HERO_CLASS: dict[int, str] = {v: k for k, v in HERO_DBF_IDS.items()}

FORMAT_TO_STR: dict[FormatType, str] = {
    FormatType.FT_WILD: "WILD",
    FormatType.FT_STANDARD: "STANDARD",
    FormatType.FT_CLASSIC: "CLASSIC",
    FormatType.FT_TWIST: "TWIST",
}

STR_TO_FORMAT: dict[str, FormatType] = {v: k for k, v in FORMAT_TO_STR.items()}


@lru_cache(maxsize=1)
def _default_cards_by_dbf() -> dict[int, dict[str, Any]]:
    """Load merged card metadata keyed by dbfId (collectible + companion + hero cards)."""
    by_dbf: dict[int, dict[str, Any]] = {}
    for path in (RAW_ALL_PATH, RAW_COLLECTIBLE_PATH, CARDS_PATH):
        if path.exists():
            for card in json.loads(path.read_text(encoding="utf-8")):
                dbf = card.get("dbfId") or card.get("dbf_id")
                if dbf is not None:
                    by_dbf[int(dbf)] = card
    return by_dbf


def _resolve_hero_class(heroes: list[int], cards_by_dbf: dict[int, dict[str, Any]]) -> str:
    for h_dbf in heroes:
        if h_dbf in DBF_TO_HERO_CLASS:
            return DBF_TO_HERO_CLASS[h_dbf]
        meta = cards_by_dbf.get(h_dbf)
        if meta and isinstance(meta.get("cardClass"), str):
            return meta["cardClass"].upper()
    raise ValueError(f"Cannot determine hero_class for hero dbfId(s): {heroes}")


def decode(
    code: str,
    *,
    cards_by_dbf: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Decode a Blizzard deckstring into a structured deck dict.

    Returns keys: `deck_code`, `hero_class`, `format`, `cards`, and `sideboards`.
    """
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Deck code must be a non-empty string.")

    cleaned_code = code.strip()
    deck = Deck.from_deckstring(cleaned_code)
    lookup = cards_by_dbf if cards_by_dbf is not None else _default_cards_by_dbf()

    hero_class = _resolve_hero_class(list(deck.heroes), lookup)
    fmt_name = FORMAT_TO_STR.get(deck.format, str(deck.format.name).replace("FT_", ""))

    card_entries: list[dict[str, Any]] = []
    for dbf_id, count in sorted(deck.cards, key=lambda x: (lookup.get(x[0], {}).get("cost", 99), x[0])):
        meta = lookup.get(int(dbf_id), {})
        name = meta.get("name", f"UNKNOWN_{dbf_id}")
        card_entries.append({"dbf_id": int(dbf_id), "name": name, "count": int(count)})

    return {
        "deck_code": cleaned_code,
        "hero_class": hero_class,
        "format": fmt_name,
        "cards": card_entries,
        "sideboards": [(int(d), int(c), int(o)) for d, c, o in deck.sideboards],
    }


def encode(deck: dict[str, Any]) -> str:
    """Encode a deck dict (`hero_class`, `format`, `cards`, optional `sideboards`) into a deckstring."""
    if not isinstance(deck, dict):
        raise ValueError("Deck must be a dictionary.")

    cards_raw = deck.get("cards")
    if not isinstance(cards_raw, list) or not cards_raw:
        raise ValueError("Deck must contain a non-empty 'cards' list.")

    hero_class = str(deck.get("hero_class", "")).upper()
    if hero_class not in HERO_DBF_IDS:
        raise ValueError(f"Unsupported or missing hero_class: {hero_class!r}")

    fmt_str = str(deck.get("format", "STANDARD")).upper()
    if fmt_str not in STR_TO_FORMAT:
        raise ValueError(f"Unsupported deck format: {fmt_str!r}")

    # Preserve original hero portrait & sideboards if a valid base deck_code is attached
    heroes = [HERO_DBF_IDS[hero_class]]
    sideboards: list[tuple[int, int, int]] = list(deck.get("sideboards") or [])
    base_code = deck.get("deck_code")
    if isinstance(base_code, str) and base_code.strip() and not base_code.startswith("EXAMPLE_"):
        try:
            orig = Deck.from_deckstring(base_code.strip())
            if orig.heroes:
                heroes = list(orig.heroes)
            if not sideboards and orig.sideboards:
                sideboards = [(int(d), int(c), int(o)) for d, c, o in orig.sideboards]
        except Exception:
            pass

    counts_by_dbf: dict[int, int] = {}
    for entry in cards_raw:
        dbf_id = int(entry["dbf_id"])
        count = int(entry["count"])
        if count <= 0:
            continue
        counts_by_dbf[dbf_id] = counts_by_dbf.get(dbf_id, 0) + count

    # Keep only sideboards whose owner card is still present in the deck
    present_dbfs = set(counts_by_dbf.keys())
    active_sideboards = [sb for sb in sideboards if sb[2] in present_dbfs]

    hs_deck = Deck()
    hs_deck.heroes = heroes
    hs_deck.format = STR_TO_FORMAT[fmt_str]
    hs_deck.cards = sorted((dbf, cnt) for dbf, cnt in counts_by_dbf.items())
    hs_deck.sideboards = active_sideboards
    return hs_deck.as_deckstring
