"""Tests for the worst-matchup data (scripts/matchups.py)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from matchups import worst_matchups  # noqa: E402
from src.pipeline import format_matchups  # noqa: E402


def row(opponent, games, winrate, deck="A"):
    return {"deck": deck, "opponent": opponent, "games": str(games), "winrate": str(winrate)}


class TestMatchups(unittest.TestCase):
    def test_selection_rule(self):
        rows = [row("A", 900, 0.1), row("Few", 199, 0.2), row("Good", 900, 0.5), row("W3", 900, 0.45),
                row("W1", 200, 0.3), row("W4", 900, 0.49), row("Blood DeathKnight", 900, 0.4),
                row("Other", 900, 0.1, deck="B")]
        self.assertEqual([m["opponent"] for m in worst_matchups(rows, "A")], ["W1", "Blood Death Knight", "W3"])

    def test_decks_and_corrupted_copies(self):
        decks = {d["deck_id"]: d for d in json.loads((ROOT / "data/decks.json").read_text(encoding="utf-8"))}
        self.assertEqual([i for i, d in decks.items() if "worst_matchups" not in d], ["D022"])
        self.assertEqual(format_matchups(decks["D001"]).splitlines()[0], "- vs Chef Druid: 27.3% winrate")
        for c in json.loads((ROOT / "data/corrupted_decks.json").read_text(encoding="utf-8")):
            original = decks[c["corruption"]["original_deck_id"]]
            self.assertEqual(c.get("worst_matchups"), original.get("worst_matchups"))


if __name__ == "__main__":
    unittest.main()
