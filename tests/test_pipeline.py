"""Unit and integration tests for R3 Stage 2 (src/llm_client.py and src/pipeline.py)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.llm_client import LLMClient, LLMResponse, estimate_cost_usd
from src.pipeline import (
    ROOT,
    build_candidate_pool,
    default_run_id,
    extract_json_object,
    format_meta_context,
    load_card_stats,
    load_cards_db,
    process_deck,
    render_prompt,
    stub_apply_changes,
)

EXAMPLES_PATH = ROOT / "data" / "examples" / "decks_example.json"
SUGG_SCHEMA = json.loads((ROOT / "schemas" / "suggestion.schema.json").read_text(encoding="utf-8"))
SUGG_VALIDATOR = Draft202012Validator(SUGG_SCHEMA, format_checker=FormatChecker())


class FakeSequenceClient:
    """Test double that yields scripted LLMResponse objects and records prompts."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict[str, str]]] = []
        self.config = type("Cfg", (), {"model": "fake-model-1", "alias": "fake"})()

    def chat(self, messages: list[dict[str, str]], *, json_mode: bool = True) -> LLMResponse:
        self.calls.append([dict(m) for m in messages])
        content = self._responses.pop(0)
        return LLMResponse(
            content=content,
            model="fake-model-1",
            input_tokens=100,
            output_tokens=50,
            cost_usd=0.001,
            latency_s=0.01,
            cached=False,
        )


class TestR3Pipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.decks = json.loads(EXAMPLES_PATH.read_text(encoding="utf-8"))
        self.meta_deck = self.decks[0]
        self.corrupted_deck = self.decks[1]

    def test_cost_estimation(self) -> None:
        self.assertAlmostEqual(estimate_cost_usd(500_000, 100_000, 2.0, 10.0), 2.0)

    def test_disk_cache_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = LLMClient("claude", dry_run=True, cache_dir=Path(tmp))
            msgs = [{"role": "user", "content": "hello"}]
            key = client._cache_key(msgs, json_mode=True)
            self.assertIsNone(client._read_cache(key))
            resp = LLMResponse(
                content='{"ok": true}',
                model="claude-sonnet-5-5",
                input_tokens=10,
                output_tokens=5,
                cost_usd=0.0001,
                latency_s=0.2,
                cached=False,
            )
            client._write_cache(key, resp)
            cached = client._read_cache(key)
            self.assertIsNotNone(cached)
            assert cached is not None
            self.assertTrue(cached.cached)
            self.assertEqual(cached.content, '{"ok": true}')

    def test_prompt_never_leaks_corruption(self) -> None:
        for strategy in ("names_only", "card_text"):
            prompt = render_prompt(self.corrupted_deck, strategy, cards=[])
            self.assertNotIn("corruption", prompt.lower())
            self.assertNotIn("Replaced two cheap aggressive cards", prompt)
            self.assertIn("Example Slow Card X", prompt)

    def test_extract_json_variants(self) -> None:
        self.assertEqual(extract_json_object('{"a": 1}'), {"a": 1})
        self.assertEqual(extract_json_object('```json\n{"a": 2}\n```'), {"a": 2})
        self.assertEqual(extract_json_object('Sure! Here is JSON:\n{"a": 3}\nHope it helps.'), {"a": 3})

    def test_dry_run_matches_suggestion_schema(self) -> None:
        client = LLMClient("claude", dry_run=True)
        for strategy in ("names_only", "card_text"):
            record, stats = process_deck(
                self.corrupted_deck,
                client=client,
                prompt_strategy=strategy,
                run_id=f"claude__{strategy}__test",
                cards=[],
                validator_fn=stub_apply_changes,
            )
            errors = list(SUGG_VALIDATOR.iter_errors(record))
            self.assertEqual(errors, [], f"Schema errors for {strategy}: {errors}")
            self.assertTrue(record["validation"]["is_legal"])
            self.assertEqual(record["attempts"], 1)
            self.assertEqual(stats["malformed_json_count"], 0)

    def test_validator_feedback_loop_retries_and_succeeds(self) -> None:
        bad_payload = json.dumps(
            {
                "analysis": {"strategy_summary": "Aggro", "synergies": ["s1"], "weaknesses": ["w1"]},
                "changes": [{"remove": "Nonexistent Card", "add": "Example Card A", "reason": "test"}],
            }
        )
        good_payload = json.dumps(
            {
                "analysis": {"strategy_summary": "Aggro", "synergies": ["s1"], "weaknesses": ["w1"]},
                "changes": [{"remove": "Example Card A", "add": "Example Card B", "reason": "fixed"}],
            }
        )
        fake = FakeSequenceClient([bad_payload, good_payload])
        record, stats = process_deck(
            self.meta_deck,
            client=fake,  # type: ignore[arg-type]
            prompt_strategy="names_only",
            run_id="fake__names_only__test",
            cards=[],
            validator_fn=stub_apply_changes,
            max_attempts=3,
        )
        self.assertTrue(record["validation"]["is_legal"])
        self.assertFalse(record["first_attempt_validation"]["is_legal"])
        self.assertTrue(len(record["first_attempt_validation"]["errors"]) > 0)
        self.assertEqual(record["malformed_json_count"], 0)
        self.assertEqual(record["attempts"], 2)
        self.assertEqual(len(fake.calls), 2)
        self.assertIn("Nonexistent Card", fake.calls[1][-1]["content"])
        self.assertEqual(stats["malformed_json_count"], 0)
        self.assertEqual(list(SUGG_VALIDATOR.iter_errors(record)), [])

    def test_malformed_json_repair_tracked(self) -> None:
        good_payload = json.dumps(
            {
                "analysis": {"strategy_summary": "Aggro", "synergies": ["s1"], "weaknesses": ["w1"]},
                "changes": [{"remove": "Example Card A", "add": "Example Card B", "reason": "ok"}],
            }
        )
        fake = FakeSequenceClient(["NOT VALID JSON {{{", good_payload])
        record, stats = process_deck(
            self.meta_deck,
            client=fake,  # type: ignore[arg-type]
            prompt_strategy="names_only",
            run_id="fake__names_only__test",
            cards=[],
            validator_fn=stub_apply_changes,
            max_attempts=3,
        )
        self.assertTrue(record["validation"]["is_legal"])
        self.assertEqual(record["attempts"], 1)
        self.assertEqual(stats["malformed_json_count"], 1)
        self.assertEqual(record["malformed_json_count"], 1)
        self.assertEqual(list(SUGG_VALIDATOR.iter_errors(record)), [])

    def test_optional_meta_context_and_no_corruption_leak(self) -> None:
        enriched = dict(self.corrupted_deck)
        enriched["archetype"] = "aggro"
        enriched["gameplan"] = "Mulligan for 1-drops and finish by turn 6."
        enriched["worst_matchups"] = [
            {"opponent": "Control Warrior", "winrate": 0.412},
            {"opponent": "Blood Death Knight", "winrate": 0.435},
        ]
        ctx = format_meta_context(enriched)
        self.assertIn("aggro", ctx)
        self.assertIn("Control Warrior: 41.2% winrate", ctx)
        self.assertNotIn("corruption", ctx.lower())
        self.assertNotIn("Replaced two cheap aggressive cards", ctx)

    def test_ablation_run_id_naming(self) -> None:
        rid_main = default_run_id("claude", "card_text", dry_run=False, temperature=0.0)
        rid_rep = default_run_id("claude", "card_text", dry_run=False, temperature=0.7, repeat_index=2)
        self.assertNotIn("rep", rid_main)
        self.assertIn("t0p7", rid_rep)
        self.assertTrue(rid_rep.endswith("__rep2"))

    def test_warnings_preserved_and_random_deck_id_valid(self) -> None:
        random_deck = dict(self.meta_deck)
        random_deck["deck_id"] = "R001"
        payload = json.dumps(
            {
                "analysis": {"strategy_summary": "Random", "synergies": ["s1"], "weaknesses": ["w1"]},
                "changes": [{"remove": "Example Card A", "add": "Example Card B", "reason": "ok"}],
            }
        )
        fake = FakeSequenceClient([payload])

        def warn_validator(deck, changes):
            return {
                "is_legal": True,
                "errors": [],
                "hallucinated_cards": [],
                "warnings": ["Start of Game condition broken for Chef Neth'rek."],
                "final_deck_code": "EXAMPLE_DECK_CODE",
            }

        record, _ = process_deck(
            random_deck,
            client=fake,  # type: ignore[arg-type]
            prompt_strategy="names_only",
            run_id="fake__names_only__test",
            cards=[],
            validator_fn=warn_validator,
        )
        self.assertTrue(record["validation"]["is_legal"])
        self.assertEqual(
            record["validation"]["warnings"],
            ["Start of Game condition broken for Chef Neth'rek."],
        )
        self.assertEqual(record["first_attempt_validation"]["warnings"], record["validation"]["warnings"])
        self.assertEqual(list(SUGG_VALIDATOR.iter_errors(record)), [])

    def test_candidate_pool_inclusion_filter_and_high_cost_neutrals(self) -> None:
        cards = load_cards_db()
        card_stats = load_card_stats()
        corrupted = json.loads((ROOT / "data" / "corrupted_decks.json").read_text(encoding="utf-8"))

        for deck in corrupted:
            pool = build_candidate_pool(deck, cards, card_stats=card_stats)
            names = {c["name"] for c in pool}
            self.assertNotIn("Timethief Rafaam", names)
            self.assertGreaterEqual(len(pool), 30)
            self.assertLessEqual(len(pool), 120)
            # High-cost neutral staples (e.g. 9-15 mana) must not be truncated away
            max_neutral_cost = max(
                (c.get("cost", 0) for c in pool if c.get("cardClass") == "NEUTRAL"),
                default=0,
            )
            self.assertGreaterEqual(max_neutral_cost, 9)
            # All ground-truth removed cards in corrupted_decks.json must remain in the pool
            for rem in deck["corruption"]["removed"]:
                self.assertIn(rem["name"], names)


if __name__ == "__main__":
    unittest.main()
