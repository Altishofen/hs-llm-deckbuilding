"""Tests for the corrupted-deck dataset (R4 Stage 2).

Checks the committed data/corrupted_decks.json against its spec and the original
meta decks, and that build_corrupted_decks.py reproduces the file byte-for-byte.
"""
from __future__ import annotations

import json
import unittest
from collections import Counter

from hearthstone.deckstrings import parse_deckstring

from scripts.build_corrupted_decks import build
from src.pipeline import ROOT, load_cards_db, render_prompt

DECKS_PATH = ROOT / "data" / "decks.json"
CARDS_PATH = ROOT / "data" / "cards.json"
SPEC_PATH = ROOT / "data" / "raw" / "corrupted_decks_spec.json"
CORRUPTED_PATH = ROOT / "data" / "corrupted_decks.json"


def _counts(deck: dict) -> Counter:
    return Counter({c["dbf_id"]: c["count"] for c in deck["cards"]})


class TestCorruptedDecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.decks = json.loads(DECKS_PATH.read_text(encoding="utf-8"))
        cls.decks_by_id = {d["deck_id"]: d for d in cls.decks}
        cls.cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
        cls.cards_by_dbf = {c["dbfId"]: c for c in cls.cards}
        cls.spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        cls.corrupted = json.loads(CORRUPTED_PATH.read_text(encoding="utf-8"))
        cls.corrupted_by_id = {d["deck_id"]: d for d in cls.corrupted}

    def test_builder_reproduces_the_committed_file(self) -> None:
        rebuilt, errors = build(self.spec, self.decks_by_id, self.cards)
        self.assertEqual(errors, [])
        self.assertEqual(rebuilt, self.corrupted)

    def test_one_corrupted_deck_per_spec_entry(self) -> None:
        self.assertEqual([d["deck_id"] for d in self.corrupted], [e["deck_id"] for e in self.spec])
        originals = [d["corruption"]["original_deck_id"] for d in self.corrupted]
        self.assertEqual(len(originals), len(set(originals)), "an original deck is corrupted twice")
        for d in self.corrupted:
            orig = self.decks_by_id[d["corruption"]["original_deck_id"]]
            self.assertIsNone(orig["corruption"], "original deck should not be corrupted itself")

    def test_cards_of_original_plus_corruption_equals_corrupted_deck(self) -> None:
        for d in self.corrupted:
            corr = d["corruption"]
            orig = self.decks_by_id[corr["original_deck_id"]]
            expected = _counts(orig)
            for c in corr["removed"]:
                expected[c["dbf_id"]] -= c["count"]
            for c in corr["inserted"]:
                expected[c["dbf_id"]] += c["count"]
            expected = +expected  # drop zero / negative entries
            self.assertEqual(dict(expected), dict(_counts(d)), d["deck_id"])
            self.assertEqual(sum(c["count"] for c in corr["removed"]),
                             sum(c["count"] for c in corr["inserted"]), d["deck_id"])
            changed = sum(c["count"] for c in corr["removed"])
            self.assertGreaterEqual(changed, 2, d["deck_id"])
            self.assertLessEqual(changed, 3, d["deck_id"])

    def test_corrupted_decks_are_legal_and_standard(self) -> None:
        for d in self.corrupted:
            cards = _counts(d)
            self.assertEqual(sum(cards.values()), 30, d["deck_id"])
            for dbf, count in cards.items():
                c = self.cards_by_dbf[dbf]
                self.assertTrue(c.get("is_standard"), f"{d['deck_id']}: {c['name']} not Standard")
                allowed = set(c.get("classes") or [])
                if c.get("cardClass"):
                    allowed.add(c["cardClass"])
                self.assertTrue(d["hero_class"] in allowed or "NEUTRAL" in allowed,
                                f"{d['deck_id']}: {c['name']}")
                limit = 1 if c.get("rarity") == "LEGENDARY" else 2
                self.assertLessEqual(count, limit, f"{d['deck_id']}: {c['name']}")

    def test_deck_code_matches_cards_and_metadata_matches_original(self) -> None:
        for d in self.corrupted:
            orig = self.decks_by_id[d["corruption"]["original_deck_id"]]
            self.assertEqual(d["name"], orig["name"])
            self.assertEqual(d["hero_class"], orig["hero_class"])
            self.assertEqual(d["patch"], orig["patch"])
            self.assertEqual(d["stats"], orig["stats"])
            decoded = dict(parse_deckstring(d["deck_code"])[0])
            self.assertEqual(decoded, dict(_counts(d)), d["deck_id"])

    def test_prompts_do_not_leak_corruption(self) -> None:
        cards = load_cards_db()
        for d in self.corrupted:
            rationale = d["corruption"]["rationale"]
            for strategy in ("names_only", "card_text"):
                prompt = render_prompt(d, strategy, cards=cards)
                self.assertNotIn(rationale, prompt, d["deck_id"])
                self.assertNotIn("[no_synergy]", prompt, d["deck_id"])
                self.assertNotIn("[curve_breaker]", prompt, d["deck_id"])
                self.assertNotIn("[weak]", prompt, d["deck_id"])
                self.assertNotIn("original_deck_id", prompt, d["deck_id"])
                # (the word "corrupted" can legitimately appear in card names such as
                #  "Corrupted Ashbringer" in the candidate pool)


if __name__ == "__main__":
    unittest.main()
