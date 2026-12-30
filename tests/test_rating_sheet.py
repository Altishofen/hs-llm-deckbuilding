"""Tests for scripts/make_rating_sheet.py and the human-rating part of src/evaluate.py (R5)."""
import json
import random
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import make_rating_sheet as rs  # noqa: E402
from src import evaluate as ev  # noqa: E402

DECK = {"deck_id": "D001", "name": "Test Druid", "hero_class": "DRUID",
        "cards": [{"name": "Innervate", "count": 2}, {"name": "Big Thing", "count": 1}]}


def _write_run(results: Path, run_id: str, deck_id: str, changes):
    d = results / run_id
    d.mkdir(parents=True, exist_ok=True)
    rec = {"deck_id": deck_id, "run_id": run_id, "changes": changes,
           "analysis": {"strategy_summary": "ramp", "synergies": ["a"], "weaknesses": ["b"]},
           "validation": {"is_legal": True, "errors": [], "hallucinated_cards": [], "warnings": []},
           "first_attempt_validation": {"is_legal": True, "errors": [], "hallucinated_cards": [], "warnings": []},
           "attempts": 1, "malformed_json_count": 0,
           "usage": {"input_tokens": 1, "output_tokens": 1, "cost_usd": 0.0}}
    (d / f"{deck_id}.json").write_text(json.dumps(rec), encoding="utf-8")


class TestAssignment(unittest.TestCase):
    def test_each_item_gets_k_distinct_raters_and_loads_are_balanced(self):
        items = [f"I{i}" for i in range(37)]
        raters = ["A", "B", "C", "D"]
        out = rs.assign(items, raters, 3, random.Random(1))
        self.assertEqual(set(out), set(items))
        for item, chosen in out.items():
            self.assertEqual(len(chosen), 3)
            self.assertEqual(len(set(chosen)), 3)
        load = Counter(r for chosen in out.values() for r in chosen)
        self.assertLessEqual(max(load.values()) - min(load.values()), 1)

    def test_per_item_larger_than_team_is_rejected(self):
        with self.assertRaises(ValueError):
            rs.assign(["I1"], ["A", "B"], 3, random.Random(1))


class TestDeckSelection(unittest.TestCase):
    def test_keeps_all_corrupted_and_random_and_samples_meta(self):
        ids = [f"D{i:03d}" for i in range(1, 25)] + [f"C{i:03d}" for i in range(1, 11)] + ["R001", "R002"]
        chosen = rs.select_decks(ids, 10, random.Random(1))
        self.assertEqual(len([d for d in chosen if d.startswith("D")]), 10)
        self.assertTrue({d for d in ids if not d.startswith("D")} <= chosen)
        self.assertEqual(rs.select_decks(ids, None, random.Random(1)), set(ids))
        self.assertEqual(rs.select_decks(ids, 99, random.Random(1)), set(ids))


class TestRendering(unittest.TestCase):
    def test_deck_sorted_by_cost(self):
        idx = ev.CardIndex([{"name": "Innervate", "cost": 0, "is_standard": True},
                            {"name": "Big Thing", "cost": 8, "is_standard": True}])
        self.assertEqual(rs.render_deck(DECK, idx), "2x Innervate (0)\n1x Big Thing (8)")

    def test_changes(self):
        self.assertEqual(rs.render_changes([]), "(no changes proposed)")
        self.assertIn("- A  ->  + B: why", rs.render_changes([{"remove": "A", "add": "B", "reason": "why"}]))


class TestEndToEnd(unittest.TestCase):
    def test_make_merge_and_evaluate_keep_sheets_blind(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            results, out = tmp / "results", tmp / "rating"
            decks_file, cards_file = tmp / "decks.json", tmp / "cards.json"
            decks = [dict(DECK, deck_id=f"D00{i}") for i in range(1, 5)]
            decks_file.write_text(json.dumps(decks), encoding="utf-8")
            cards_file.write_text(json.dumps([{"name": "Innervate", "cost": 0}, {"name": "Big Thing", "cost": 8}]),
                                  encoding="utf-8")
            for model in ("claude", "deepseek"):
                for d in decks:
                    _write_run(results, f"{model}__card_text__2026-12-29", d["deck_id"],
                               [{"remove": "Big Thing", "add": "Innervate", "reason": "curve"}])
            _write_run(results, "pilot__claude__card_text__2026-12-28", "D001", [])

            common = ["--results", str(results), "--decks", str(decks_file), "--cards", str(cards_file),
                      "--out", str(out), "--all-decks"]
            self.assertEqual(rs.main(["make", "--raters", "A", "B", "C", "D", "--expert", "X", *common]), 0)

            # Sheets must not reveal the condition.
            for sheet in (out / "sheets").glob("*.csv"):
                text = sheet.read_text(encoding="utf-8")
                for leak in ("claude", "deepseek", "card_text", "names_only", "2026-12-29"):
                    self.assertNotIn(leak, text, f"{leak!r} leaked into {sheet.name}")
            calib = ev.read_csv(out / "calibration.csv")
            self.assertEqual(len(calib), 1)  # only one pilot item exists

            key = ev.read_csv(out / "PRIVATE_key.csv")
            self.assertEqual(len(key), 8)
            expert_rows = ev.read_csv(out / "sheets" / "ratings_X.csv")
            self.assertEqual(len(expert_rows), 8)

            # Fill the sheets: claude items get higher scores, raters agree.
            cond = {r["item_id"]: r["model"] for r in key}
            for sheet in (out / "sheets").glob("ratings_*.csv"):
                rows = ev.read_csv(sheet)
                for r in rows:
                    score = "5" if cond[r["item_id"]] == "claude" else "2"
                    r.update({"H1": score, "H2": score, "H3": score})
                rs.write_csv(sheet, rs.SHEET_FIELDS, rows)
            merged = out / "ratings.csv"
            files = [str(p) for p in sorted((out / "sheets").glob("ratings_*.csv"))]
            self.assertEqual(rs.main(["merge", *files, "--out", str(merged)]), 0)

            human = ev.human_rating_summary(merged, out / "PRIVATE_key.csv", expert="X")
            means = {(r["group"], r["model"], r["metric"]): r["value"] for r in human
                     if r.get("deck_set", "all") == "all"}
            self.assertIn(("team", "claude", "H1_mean"), {(r["group"], r["model"], r["metric"]) for r in human
                                                          if r.get("deck_set") == "meta"})
            self.assertEqual(means[("team", "claude", "H1_mean")], 5.0)
            self.assertEqual(means[("expert", "deepseek", "H2_mean")], 2.0)
            alpha = next(r for r in human if r["metric"] == "H1_alpha")
            self.assertAlmostEqual(alpha["value"], 1.0)
            rho = next(r for r in human if r["metric"] == "H1_spearman")
            self.assertAlmostEqual(rho["value"], 1.0)

    def test_meta_sample_keeps_every_condition_of_a_selected_deck(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            results, out = tmp / "results", tmp / "rating"
            decks = [dict(DECK, deck_id=f"D00{i}") for i in range(1, 7)] + [dict(DECK, deck_id="C001")]
            (tmp / "decks.json").write_text(json.dumps(decks), encoding="utf-8")
            (tmp / "cards.json").write_text("[]", encoding="utf-8")
            for model in ("claude", "deepseek"):
                for prompt in ("card_text", "names_only"):
                    for d in decks:
                        _write_run(results, f"{model}__{prompt}__2026-12-29", d["deck_id"], [])
            rc = rs.main(["make", "--raters", "A", "B", "C", "--meta-sample", "2", "--results", str(results),
                          "--decks", str(tmp / "decks.json"), "--cards", str(tmp / "cards.json"), "--out", str(out)])
            self.assertEqual(rc, 0)
            key = ev.read_csv(out / "PRIVATE_key.csv")
            per_deck = Counter(r["deck_id"] for r in key)
            self.assertEqual(len(per_deck), 3)                 # C001 + 2 sampled meta decks
            self.assertIn("C001", per_deck)
            self.assertTrue(all(n == 4 for n in per_deck.values()))  # all 4 conditions kept

    def test_merge_flags_invalid_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / "ratings_A.csv"
            rs.write_csv(sheet, rs.SHEET_FIELDS, [{"item_id": "I1", "H1": "6", "H2": "", "H3": "3"}])
            self.assertEqual(rs.main(["merge", str(sheet), "--out", str(Path(tmp) / "r.csv")]), 1)
            row = ev.read_csv(Path(tmp) / "r.csv")[0]
            self.assertEqual((row["rater"], row["H1"], row["H2"], row["H3"]), ("A", "", "", "3"))


if __name__ == "__main__":
    unittest.main()
