"""Generate 5 deterministic Standard-legal 30-card random baseline decks (R2).

Usage:
    python scripts/make_random_decks.py
    python scripts/make_random_decks.py --seed 42 --count 5 --out data/random_decks.json

Outputs decks matching schemas/deck.schema.json with deck_id R001..R005.
Excludes Fabled/Fabled+ cards, sideboard-requiring cards, and Start-of-Game
build-around cards so every generated list is a clean 30-card baseline that
passes strict validation (`validate_deck(..., strict_start_of_game=True)`).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.deckcodes import encode  # noqa: E402
from src.validator import (  # noqa: E402
    CardDatabase,
    OLD_GOD_NAMES,
    get_default_db,
    validate_deck,
)

DEFAULT_OUT = ROOT / "data" / "random_decks.json"
PATCH = "37.2.2"
COLLECTED_AT = "2026-12-30"
DEFAULT_CLASSES = ["DRUID", "MAGE", "PALADIN", "PRIEST", "WARRIOR"]

EXCLUDED_NAMES = {
    # Sideboard / deck-building token owners
    "Commander Beatrix",
    "King of the Underbelly",
    "E.T.C., Band Manager",
    # Conditional Start-of-Game build-arounds
    "Chef Neth'rek",
    "Mug'Zee",
    "Hamuul Runetotem",
    # Deck-size modifiers
    "Timethief Rafaam",
}


def _is_eligible_card(card: dict[str, Any], hero_class: str, db: CardDatabase) -> bool:
    if not db.card_is_standard(card):
        return False
    if card.get("type") == "HERO" and card.get("rarity") is None:
        return False
    if not db.card_allows_class(card, hero_class):
        return False
    name = card.get("name", "")
    if not name or name in EXCLUDED_NAMES:
        return False
    text = str(card.get("text") or "")
    if "Fabled" in text or "Fabled" in (card.get("mechanics") or []):
        return False
    return True


def build_random_deck(
    deck_id: str,
    hero_class: str,
    rng: random.Random,
    db: CardDatabase,
) -> dict[str, Any]:
    """Sample one valid 30-card Standard-legal deck for `hero_class`."""
    # Deduplicate by card name (CardDatabase may have multiple Standard-eligible printings;
    # keep the canonical first Standard+class-legal variant sorted by dbfId).
    by_name: dict[str, dict[str, Any]] = {}
    for card in sorted(db.cards, key=lambda c: int(c["dbfId"])):
        if _is_eligible_card(card, hero_class, db):
            by_name.setdefault(card["name"], card)

    pool = list(by_name.values())
    rng.shuffle(pool)

    chosen: list[dict[str, Any]] = []
    total = 0
    old_god_count = 0

    for card in pool:
        if total == 30:
            break
        is_old_god = card["name"] in OLD_GOD_NAMES or str(card.get("text", "")).startswith("Old God")
        if is_old_god and old_god_count >= 1:
            continue

        is_legendary = str(card.get("rarity") or "").upper() == "LEGENDARY"
        remaining = 30 - total
        if is_legendary or remaining == 1:
            cnt = 1
        else:
            cnt = rng.choice([1, 2])

        chosen.append(
            {
                "dbf_id": int(card["dbfId"]),
                "name": card["name"],
                "count": cnt,
                "_cost": int(card.get("cost") if card.get("cost") is not None else 99),
            }
        )
        total += cnt
        if is_old_god:
            old_god_count += 1

    if total != 30:
        raise RuntimeError(f"Could not reach 30 cards for {hero_class} (got {total}).")

    chosen.sort(key=lambda c: (c["_cost"], c["dbf_id"]))
    cards_out = [{"dbf_id": c["dbf_id"], "name": c["name"], "count": c["count"]} for c in chosen]

    deck: dict[str, Any] = {
        "deck_id": deck_id,
        "deck_code": "",
        "name": f"Random Baseline {hero_class.title()}",
        "hero_class": hero_class,
        "format": "STANDARD",
        "cards": cards_out,
        "stats": {
            "winrate": 0.0,
            "games": 0,
            "source": "other",
            "collected_at": COLLECTED_AT,
        },
        "patch": PATCH,
        "corruption": None,
    }
    deck["deck_code"] = encode(deck)

    check = validate_deck(deck, cards_db=db, strict_start_of_game=True)
    if not check["is_legal"]:
        raise RuntimeError(f"Generated random deck {deck_id} failed validation: {check['errors']}")
    return deck


def build_all(
    *,
    count: int = 5,
    seed: int = 42,
    classes: list[str] | None = None,
    db: CardDatabase | None = None,
) -> list[dict[str, Any]]:
    """Build `count` deterministic Standard-legal random baseline decks."""
    card_db = db or get_default_db()
    rng = random.Random(seed)
    class_cycle = classes or DEFAULT_CLASSES
    decks: list[dict[str, Any]] = []
    for idx in range(count):
        deck_id = f"R{idx + 1:03d}"
        hero_class = class_cycle[idx % len(class_cycle)]
        decks.append(build_random_deck(deck_id, hero_class, rng, card_db))
    return decks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate random Standard-legal baseline decks (R2).")
    parser.add_argument("--count", type=int, default=5, help="Number of decks to generate (default: 5)")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for reproducibility (default: 42)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output JSON path")
    args = parser.parse_args(argv)

    decks = build_all(count=args.count, seed=args.seed)
    out_path = args.out if args.out.is_absolute() else ROOT / args.out
    out_path.write_text(json.dumps(decks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(decks)} random Standard-legal decks -> {out_path.relative_to(ROOT)}")
    for d in decks:
        print(f"  {d['deck_id']} | {d['hero_class']:10s} | {d['name']} | {d['deck_code'][:24]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
