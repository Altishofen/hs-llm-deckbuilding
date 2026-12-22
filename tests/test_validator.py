"""Unit and integration tests for src/validator.py (Role 2 — Validator & Tools)."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.deckcodes import decode
from src.llm_client import LLMClient
from src.pipeline import load_validator_fn, process_deck
from src.validator import (
    apply_changes,
    check_start_of_game_conditions,
    get_default_db,
    validate_deck,
)

ROOT = Path(__file__).resolve().parent.parent
DECKS_PATH = ROOT / "data" / "decks.json"
CORRUPTED_PATH = ROOT / "data" / "corrupted_decks.json"
SUGG_SCHEMA = json.loads((ROOT / "schemas" / "suggestion.schema.json").read_text(encoding="utf-8"))
SUGG_VALIDATOR = Draft202012Validator(SUGG_SCHEMA, format_checker=FormatChecker())


class TestValidator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = get_default_db()
        cls.decks = json.loads(DECKS_PATH.read_text(encoding="utf-8"))
        cls.decks_by_id = {d["deck_id"]: d for d in cls.decks}
        cls.corrupted = json.loads(CORRUPTED_PATH.read_text(encoding="utf-8"))
        cls.corrupted_by_id = {d["deck_id"]: d for d in cls.corrupted}

    def test_all_real_meta_decks_pass(self) -> None:
        for deck in self.decks:
            res = validate_deck(deck, cards_db=self.db)
            self.assertTrue(res["is_legal"], f"{deck['deck_id']} failed: {res['errors']}")
            self.assertEqual(res["hallucinated_cards"], [], deck["deck_id"])

    def test_all_real_corrupted_decks_pass(self) -> None:
        for deck in self.corrupted:
            res = validate_deck(deck, cards_db=self.db)
            self.assertTrue(res["is_legal"], f"{deck['deck_id']} failed: {res['errors']}")
            self.assertEqual(res["hallucinated_cards"], [], deck["deck_id"])

    def test_deck_size_pass_and_fail(self) -> None:
        base = copy.deepcopy(self.decks_by_id["D001"])
        self.assertTrue(validate_deck(base, cards_db=self.db)["is_legal"])

        short_deck = copy.deepcopy(base)
        short_deck["cards"][0]["count"] = 1  # 29 cards if originally 2
        if sum(c["count"] for c in short_deck["cards"]) == 30:
            short_deck["cards"].pop()
        res_short = validate_deck(short_deck, cards_db=self.db)
        self.assertFalse(res_short["is_legal"])
        self.assertTrue(any("expected exactly 30" in e for e in res_short["errors"]))

        long_deck = copy.deepcopy(base)
        long_deck["cards"].append({"dbf_id": 69542, "name": "Sen'jin Shieldmasta", "count": 1})
        res_long = validate_deck(long_deck, cards_db=self.db)
        self.assertFalse(res_long["is_legal"])
        self.assertTrue(any("31 cards" in e for e in res_long["errors"]))

    def test_copy_limits_regular_and_legendary(self) -> None:
        # Non-legendary: 2 copies ok, 3 copies fail
        deck = copy.deepcopy(self.decks_by_id["D001"])  # DRUID, has 2x Innervate (dbf_id 69550)
        res_two = apply_changes(
            deck,
            [{"remove": "Innervate", "add": "Sen'jin Shieldmasta", "reason": "test"}],
            cards_db=self.db,
        )
        self.assertTrue(res_two["is_legal"], res_two["errors"])

        over_regular = copy.deepcopy(deck)
        # Swap a 1-copy or 2-copy card so Sen'jin Shieldmasta hits 3 copies via apply_changes
        over_regular["cards"][-1]["count"] = 1
        over_regular["cards"].append({"dbf_id": 69542, "name": "Sen'jin Shieldmasta", "count": 2})
        # Adjust total back to 30
        while sum(c["count"] for c in over_regular["cards"]) > 30:
            for c in over_regular["cards"]:
                if c["name"] != "Sen'jin Shieldmasta":
                    if c["count"] == 2:
                        c["count"] = 1
                        break
                    over_regular["cards"].remove(c)
                    break
        res_three = apply_changes(
            over_regular,
            [{"remove": over_regular["cards"][0]["name"], "add": "Sen'jin Shieldmasta", "reason": "3rd copy"}],
            cards_db=self.db,
        )
        self.assertFalse(res_three["is_legal"])
        self.assertTrue(any("Too many copies" in e for e in res_three["errors"]))

        # Legendary: 2 copies fail (try adding a second copy of a Legendary already in deck)
        leg_entry = next(
            c for c in deck["cards"]
            if self.db.by_dbf[c["dbf_id"]].get("rarity") == "LEGENDARY"
        )
        rem_entry = next(c for c in deck["cards"] if c["name"] != leg_entry["name"])
        res_leg = apply_changes(
            deck,
            [{"remove": rem_entry["name"], "add": leg_entry["name"], "reason": "dup legendary"}],
            cards_db=self.db,
        )
        self.assertFalse(res_leg["is_legal"])
        self.assertTrue(any("Legendary" in e for e in res_leg["errors"]))

    def test_class_and_multiclass_legality(self) -> None:
        warrior = copy.deepcopy(self.decks_by_id["D006"])  # Yogg Warrior
        rem_card = next(c["name"] for c in warrior["cards"] if c["name"] != "Deathwing, Worldbreaker")

        # Multi-class card Deathwing, Worldbreaker includes WARRIOR (and 5 other classes)
        if not any(c["name"] == "Deathwing, Worldbreaker" for c in warrior["cards"]):
            res_multi = apply_changes(
                warrior,
                [{"remove": rem_card, "add": "Deathwing, Worldbreaker", "reason": "multi-class legal"}],
                cards_db=self.db,
            )
            self.assertTrue(res_multi["is_legal"], res_multi["errors"])

        # Mage class card in Warrior deck should fail
        res_wrong = apply_changes(
            warrior,
            [{"remove": rem_card, "add": "Fireball", "reason": "wrong class"}],
            cards_db=self.db,
        )
        self.assertFalse(res_wrong["is_legal"])
        self.assertTrue(any("Class illegality" in e for e in res_wrong["errors"]))

    def test_standard_legality_and_core_duplicate_resolution(self) -> None:
        druid = copy.deepcopy(self.decks_by_id["D001"])
        rem_card = druid["cards"][0]["name"]

        # Stranglethorn Tiger exists in EXPERT1 (Wild), VANILLA (Wild), and CORE (Standard).
        # Validator must pick the CORE Standard copy.
        res_core = apply_changes(
            druid,
            [{"remove": rem_card, "add": "Stranglethorn Tiger", "reason": "Core neutral"}],
            cards_db=self.db,
        )
        self.assertTrue(res_core["is_legal"], res_core["errors"])

        # Wild-only card (e.g., Dr. Boom from GVG) must fail Standard check
        wild_card = next(
            c["name"] for c in self.db.cards
            if not self.db.card_is_standard(c)
            and c.get("cardClass") == "NEUTRAL"
            and c["name"] not in {x["name"] for x in self.db.cards if self.db.card_is_standard(x)}
        )
        res_wild = apply_changes(
            druid,
            [{"remove": rem_card, "add": wild_card, "reason": "wild card"}],
            cards_db=self.db,
        )
        self.assertFalse(res_wild["is_legal"])
        self.assertTrue(any("not legal in Standard" in e for e in res_wild["errors"]))
        self.assertIn(wild_card, res_wild["hallucinated_cards"])

    def test_typo_vs_hallucinated_card_distinction(self) -> None:
        mage = copy.deepcopy(self.decks_by_id["D012"])  # Burn Mage
        rem_card = mage["cards"][0]["name"]

        res_typo = apply_changes(
            mage,
            [{"remove": rem_card, "add": "Fireballl", "reason": "typo test"}],
            cards_db=self.db,
        )
        self.assertFalse(res_typo["is_legal"])
        self.assertIn("Fireballl", res_typo["hallucinated_cards"])
        self.assertTrue(any("likely typo for 'Fireball'" in e for e in res_typo["errors"]))

        res_fake = apply_changes(
            mage,
            [{"remove": rem_card, "add": "Chrono Megalodon Overlord", "reason": "invented"}],
            cards_db=self.db,
        )
        self.assertFalse(res_fake["is_legal"])
        self.assertIn("Chrono Megalodon Overlord", res_fake["hallucinated_cards"])
        self.assertTrue(any("hallucinated/non-existent" in e.lower() for e in res_fake["errors"]))

    def test_death_knight_rune_limit(self) -> None:
        blood_dk = copy.deepcopy(self.decks_by_id["D009"])  # Blood DK (3 Blood runes)
        frost_card = next(
            c["name"] for c in self.db.cards
            if self.db.card_is_standard(c)
            and c.get("cardClass") == "DEATHKNIGHT"
            and self.db.get_runes(c).get("frost", 0) >= 1
        )
        rem_card = next(
            c["name"] for c in blood_dk["cards"]
            if self.db.get_runes(self.db.by_dbf[c["dbf_id"]]).get("blood", 0) < 3
        )
        res = apply_changes(
            blood_dk,
            [{"remove": rem_card, "add": frost_card, "reason": "violates 3-blood runes"}],
            cards_db=self.db,
        )
        self.assertFalse(res["is_legal"])
        self.assertTrue(any("rune limit exceeded" in e.lower() for e in res["errors"]))

    def test_old_god_limit(self) -> None:
        cthun_druid = copy.deepcopy(self.decks_by_id["D001"])  # Contains C'Thun, Eye of the Empire
        rem_card = next(c["name"] for c in cthun_druid["cards"] if c["name"] != "C'Thun, Eye of the Empire")
        res = apply_changes(
            cthun_druid,
            [{"remove": rem_card, "add": "N'Zoth, Dream's End", "reason": "second Old God"}],
            cards_db=self.db,
        )
        self.assertFalse(res["is_legal"])
        self.assertTrue(any("Old God" in e for e in res["errors"]))

    def test_start_of_game_conditions_warning_vs_strict(self) -> None:
        # Clean meta decks satisfy Start of Game conditions
        self.assertEqual(check_start_of_game_conditions(self.decks_by_id["D003"], cards_db=self.db), [])
        self.assertEqual(check_start_of_game_conditions(self.decks_by_id["D002"], cards_db=self.db), [])

        # Corrupted C002 (Chef Druid + 10-cost card) & C003 (Zee Shaman + spell):
        # legal by default (strategic error for LLM to catch), flagged if strict_start_of_game=True.
        for cid in ("C002", "C003"):
            cdeck = self.corrupted_by_id[cid]
            default_res = validate_deck(cdeck, cards_db=self.db)
            self.assertTrue(default_res["is_legal"], default_res["errors"])
            self.assertTrue(len(default_res["warnings"]) >= 1)

            strict_res = validate_deck(cdeck, cards_db=self.db, strict_start_of_game=True)
            self.assertFalse(strict_res["is_legal"])

    def test_apply_changes_rules_and_deckcode_output(self) -> None:
        druid = copy.deepcopy(self.decks_by_id["D001"])

        # Removing 2 copies of the same card using 2 entries + adding 2 valid cards
        res_ok = apply_changes(
            druid,
            [
                {"remove": "Innervate", "add": "Sen'jin Shieldmasta", "reason": "test 1"},
                {"remove": "Innervate", "add": "Sen'jin Shieldmasta", "reason": "test 2"},
            ],
            cards_db=self.db,
        )
        self.assertTrue(res_ok["is_legal"], res_ok["errors"])
        self.assertIsNotNone(res_ok["final_deck_code"])
        decoded = decode(res_ok["final_deck_code"])
        names_counts = {c["name"]: c["count"] for c in decoded["cards"]}
        self.assertNotIn("Innervate", names_counts)
        self.assertEqual(names_counts["Sen'jin Shieldmasta"], 2)

        # >3 changes fails
        res_too_many = apply_changes(
            druid,
            [
                {"remove": "Innervate", "add": "Sen'jin Shieldmasta", "reason": "1"},
                {"remove": "Innervate", "add": "Sen'jin Shieldmasta", "reason": "2"},
                {"remove": "Wrath", "add": "Fire Fly", "reason": "3"},
                {"remove": "Wrath", "add": "Fire Fly", "reason": "4"},
            ],
            cards_db=self.db,
        )
        self.assertFalse(res_too_many["is_legal"])
        self.assertIsNone(res_too_many["final_deck_code"])

        # Removing card not in deck fails
        res_missing = apply_changes(
            druid,
            [{"remove": "Fireball", "add": "Sen'jin Shieldmasta", "reason": "not in deck"}],
            cards_db=self.db,
        )
        self.assertFalse(res_missing["is_legal"])
        self.assertIsNone(res_missing["final_deck_code"])

        # Fabled companion cannot be added or removed independently
        warrior_fabled = copy.deepcopy(self.decks_by_id["D007"])
        res_fabled_add = apply_changes(
            druid,
            [{"remove": "Innervate", "add": "Broll, Blood Fighter", "reason": "token"}],
            cards_db=self.db,
        )
        self.assertFalse(res_fabled_add["is_legal"])

        res_fabled_rem = apply_changes(
            warrior_fabled,
            [{"remove": "Broll, Blood Fighter", "add": "Sen'jin Shieldmasta", "reason": "remove token"}],
            cards_db=self.db,
        )
        self.assertFalse(res_fabled_rem["is_legal"])

    def test_pipeline_auto_imports_r2_validator_and_dry_run_passes(self) -> None:
        fn, name = load_validator_fn()
        self.assertEqual(name, "src.validator.apply_changes")

        client = LLMClient("claude", dry_run=True)
        for deck_id in ("D001", "D009", "D017"):
            deck = self.decks_by_id[deck_id]
            record, stats = process_deck(
                deck,
                client=client,
                prompt_strategy="names_only",
                run_id="r2_integration__test",
                cards=self.db.cards,
                validator_fn=fn,
            )
            self.assertEqual(list(SUGG_VALIDATOR.iter_errors(record)), [])
            self.assertTrue(record["validation"]["is_legal"], f"{deck_id}: {record['validation']}")
            self.assertIsNotNone(record["final_deck_code"])
            self.assertEqual(stats["malformed_json_count"], 0)


if __name__ == "__main__":
    unittest.main()
