"""Week 1 verification script (Role 2): decode/encode real Standard deck codes
and verify all dbf_ids resolve against data/raw/cards.collectible.json.

Usage:
    .venv/bin/python scripts/verify_deckcodes.py
"""
import json
from pathlib import Path
from hearthstone.deckstrings import Deck

ROOT = Path(__file__).resolve().parent.parent
CARDS_PATH = ROOT / "data/raw/cards.collectible.json"

SAMPLE_DECKS = {
    "Cannon Warrior": "AAECAQcG69YHstgHq+AH3fEHj/cHw4sIDOPmBqWFB8eHB+iHB5XCB5vCB5zCB6ngB/vgB5L3B5v3B4f8BwAA",
    "Pure Paladin": "AAECAZ8FCJyfBLSBB7iyB+XBB53dB9fiB5f6B7KACAvunwSF/gXP/gbLqQfErge+sgeDwgfc1QeZ3Qfx8Aev9gcAAQGa3Qed3QcAAA==",
    "Shaman": "AAECAaoICMODB4++B9C/B4LUB5vUB9DbB4jdB/OJCAvt5gbXlwfgnQexsAfJwAfI5QfX6Qfm/Qe3/gfA/wf7iQgAAA==",
}


def main() -> None:
    if not CARDS_PATH.exists():
        raise FileNotFoundError(f"Missing {CARDS_PATH}. Download HearthstoneJSON first.")

    cards_by_dbf = {
        c["dbfId"]: c
        for c in json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    }

    for name, code in SAMPLE_DECKS.items():
        deck = Deck.from_deckstring(code)
        reencoded = deck.as_deckstring
        total_cards = sum(count for _, count in deck.cards)
        missing = [dbf for dbf, _ in deck.cards if dbf not in cards_by_dbf]
        hero_names = [cards_by_dbf.get(h, {}).get("name", f"UNKNOWN({h})") for h in deck.heroes]

        print(f"=== {name} ===")
        print(f"  Format      : {deck.format.name} ({int(deck.format)})")
        print(f"  Heroes      : {hero_names}")
        print(f"  Total cards : {total_cards}")
        print(f"  Sideboards  : {len(deck.sideboards)}")
        print(f"  Missing dbf : {missing}")
        print(f"  Round-trip  : {'OK' if reencoded == code else 'DIFF'}")


if __name__ == "__main__":
    main()
