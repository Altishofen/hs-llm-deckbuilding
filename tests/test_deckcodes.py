"""Unit tests for src/deckcodes.py (Role 2 — Validator & Tools)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.deckcodes import HERO_DBF_IDS, decode, encode

ROOT = Path(__file__).resolve().parent.parent
DECKS_PATH = ROOT / "data" / "decks.json"


class TestDeckCodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.decks = json.loads(DECKS_PATH.read_text(encoding="utf-8"))
        cls.decks_by_id = {d["deck_id"]: d for d in cls.decks}

    def test_decode_and_roundtrip_all_meta_decks(self) -> None:
        for deck in self.decks:
            decoded = decode(deck["deck_code"])
            self.assertEqual(decoded["hero_class"], deck["hero_class"], deck["deck_id"])
            self.assertEqual(decoded["format"], "STANDARD", deck["deck_id"])
            self.assertEqual(sum(c["count"] for c in decoded["cards"]), 30, deck["deck_id"])
            orig_counts = {c["dbf_id"]: c["count"] for c in deck["cards"]}
            dec_counts = {c["dbf_id"]: c["count"] for c in decoded["cards"]}
            self.assertEqual(dec_counts, orig_counts, deck["deck_id"])
            reencoded = encode(decoded)
            self.assertEqual(decode(reencoded)["cards"], decoded["cards"], deck["deck_id"])

    def test_encode_preserves_and_prunes_sideboards(self) -> None:
        pure_paladin = self.decks_by_id["D017"]
        decoded = decode(pure_paladin["deck_code"])
        self.assertTrue(decoded["sideboards"], "Expected D017 to have a Commander Beatrix sideboard")

        # Sideboard stays when Commander Beatrix (126621) stays in deck
        kept_code = encode(decoded)
        self.assertEqual(decode(kept_code)["sideboards"], decoded["sideboards"])

        # Sideboard is dropped cleanly if Commander Beatrix is removed
        without_beatrix = dict(decoded)
        without_beatrix["cards"] = [c for c in decoded["cards"] if c["dbf_id"] != 126621]
        dropped_code = encode(without_beatrix)
        self.assertEqual(decode(dropped_code)["sideboards"], [])

    def test_all_eleven_classes_roundtrip(self) -> None:
        sample_cards = self.decks[0]["cards"]
        for hero_class in HERO_DBF_IDS:
            code = encode({"hero_class": hero_class, "format": "STANDARD", "cards": sample_cards})
            decoded = decode(code)
            self.assertEqual(decoded["hero_class"], hero_class)

    def test_invalid_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            decode("")
        with self.assertRaises(Exception):
            decode("NOT_A_VALID_DECKSTRING")
        with self.assertRaises(ValueError):
            encode({"hero_class": "INVALID_CLASS", "format": "STANDARD", "cards": self.decks[0]["cards"]})
        with self.assertRaises(ValueError):
            encode({"hero_class": "MAGE", "format": "STANDARD", "cards": []})


if __name__ == "__main__":
    unittest.main()
