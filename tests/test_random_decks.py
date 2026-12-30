"""Tests for the randomized Standard-legal baseline decks (R2 Stage 2)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from scripts.make_random_decks import build_all
from src.deckcodes import decode
from src.llm_client import LLMClient
from src.pipeline import load_validator_fn, process_deck
from src.validator import get_default_db, validate_deck

ROOT = Path(__file__).resolve().parent.parent
RANDOM_PATH = ROOT / "data" / "random_decks.json"
DECK_SCHEMA = json.loads((ROOT / "schemas" / "deck.schema.json").read_text(encoding="utf-8"))
DECK_VALIDATOR = Draft202012Validator(DECK_SCHEMA, format_checker=FormatChecker())
SUGG_SCHEMA = json.loads((ROOT / "schemas" / "suggestion.schema.json").read_text(encoding="utf-8"))
SUGG_VALIDATOR = Draft202012Validator(SUGG_SCHEMA, format_checker=FormatChecker())


class TestRandomDecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = get_default_db()
        cls.decks = json.loads(RANDOM_PATH.read_text(encoding="utf-8"))

    def test_builder_reproduces_committed_file(self) -> None:
        rebuilt = build_all(count=5, seed=42, db=self.db)
        self.assertEqual(rebuilt, self.decks)

    def test_schema_and_ids(self) -> None:
        errors = list(DECK_VALIDATOR.iter_errors(self.decks))
        self.assertEqual(errors, [])
        self.assertEqual([d["deck_id"] for d in self.decks], ["R001", "R002", "R003", "R004", "R005"])
        classes = [d["hero_class"] for d in self.decks]
        self.assertEqual(len(set(classes)), 5)

    def test_all_random_decks_pass_strict_validation_and_roundtrip(self) -> None:
        for deck in self.decks:
            self.assertIsNone(deck["corruption"])
            res = validate_deck(deck, cards_db=self.db, strict_start_of_game=True)
            self.assertTrue(res["is_legal"], f"{deck['deck_id']}: {res['errors']}")
            self.assertEqual(res["warnings"], [], deck["deck_id"])
            decoded = decode(deck["deck_code"])
            self.assertEqual(
                {c["dbf_id"]: c["count"] for c in decoded["cards"]},
                {c["dbf_id"]: c["count"] for c in deck["cards"]},
                deck["deck_id"],
            )

    def test_pipeline_dry_run_on_random_deck(self) -> None:
        fn, name = load_validator_fn()
        self.assertEqual(name, "src.validator.apply_changes")
        client = LLMClient("claude", dry_run=True)
        record, _ = process_deck(
            self.decks[0],
            client=client,
            prompt_strategy="names_only",
            run_id="r2_random_test",
            cards=self.db.cards,
            validator_fn=fn,
        )
        self.assertEqual(list(SUGG_VALIDATOR.iter_errors(record)), [])
        self.assertTrue(record["validation"]["is_legal"])


if __name__ == "__main__":
    unittest.main()
