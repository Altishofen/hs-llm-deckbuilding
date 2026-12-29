"""Tests for the meta variants and inclusion rates (scripts/build_meta_variants.py)."""
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import build_meta_variants as meta  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class TestMetaVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.decks = load("data/decks.json")
        cls.data = load("data/meta_variants.json")
        cls.stats = load("data/card_stats.json")
        cls.cards = {c["dbfId"]: c for c in load("data/raw/cards.json")}
        cls.standard = {c["name"] for c in load("data/cards.json") if c["is_standard"]}

    def test_inclusion_rule(self):
        lists = [{"games": 300, "cards": Counter({1: 2, 2: 1})}, {"games": 100, "cards": Counter({1: 1})}]
        self.assertEqual(meta.inclusion(lists), {1: {"rate": 1.0, "rate_games": 1.0},
                                                 2: {"rate": 0.5, "rate_games": 0.75}})

    def test_file_matches_raw_data(self):
        built = meta.variants(self.decks, load("data/raw/cards.json"))
        self.assertEqual(list(built), list(self.data["archetypes"]))
        for name, a in built.items():
            saved = self.data["archetypes"][name]["variants"]
            self.assertEqual([v["cards"] for v in a["variants"]],
                             [Counter({c["dbf_id"]: c["count"] for c in v["cards"]}) for v in saved])
            self.assertEqual([v["games"] for v in a["variants"]], [v["games"] for v in saved])

    def test_lists_are_legal_size_class_and_format(self):
        for name, a in self.data["archetypes"].items():
            seen = set()
            for v in a["variants"]:
                self.assertEqual(sum(c["count"] for c in v["cards"]), 30, name)
                self.assertGreaterEqual(v["games"], meta.MIN_GAMES)
                key = tuple(sorted((c["dbf_id"], c["count"]) for c in v["cards"]))
                self.assertNotIn(key, seen, f"{name}: list counted twice")
                seen.add(key)
                for c in v["cards"]:
                    card = self.cards[c["dbf_id"]]
                    classes = card.get("classes") or [card["cardClass"]]
                    self.assertTrue({a["hero_class"], "NEUTRAL"} & set(classes), f"{name}: {c['name']}")
                    if card.get("collectible"):
                        self.assertIn(c["name"], self.standard, name)

    def test_every_deck_is_one_variant_of_its_archetype(self):
        for deck in self.decks:
            a = self.data["archetypes"][self.data["deck_archetypes"][deck["deck_id"]]]
            self.assertEqual(sum(v["same_as"] == deck["deck_id"] for v in a["variants"]), 1)

    def test_card_stats_hold_the_same_rates(self):
        stats = {c["dbf_id"]: c["inclusion"] for c in self.stats["cards"]}
        for deck in self.decks:
            did = deck["deck_id"]
            lists = self.data["archetypes"][self.data["deck_archetypes"][did]]["variants"]
            for c in deck["cards"]:
                share = sum(any(x["dbf_id"] == c["dbf_id"] for x in v["cards"]) for v in lists) / len(lists)
                self.assertAlmostEqual(stats[c["dbf_id"]]["by_deck"][did]["rate"], share, places=3)


if __name__ == "__main__":
    unittest.main()
