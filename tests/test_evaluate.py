"""Unit tests for src/evaluate.py (R5). Expected values are computed by hand.

Run with: python -m unittest discover -s tests -v   (same as CI)
"""
import unittest
from collections import Counter

from src import evaluate as ev


class _Index(ev.CardIndex):
    def __init__(self, costs):
        self.cost = costs


def _rec(**kw):
    base = {
        "deck_id": "C001",
        "changes": [],
        "analysis": {"weaknesses": []},
        "validation": {"is_legal": True, "errors": [], "hallucinated_cards": [], "warnings": []},
        "first_attempt_validation": {"is_legal": True, "errors": [], "hallucinated_cards": [], "warnings": []},
        "malformed_json_count": 0,
        "attempts": 1,
        "usage": {"input_tokens": 100, "output_tokens": 50, "cost_usd": 0.01},
    }
    base.update(kw)
    return base


CORRUPTED = {
    "deck_id": "C001",
    "hero_class": "DRUID",
    "cards": [{"name": "Good", "count": 1}, {"name": "Bad A", "count": 2}, {"name": "Bad B", "count": 1}],
    "corruption": {
        "original_deck_id": "D001",
        "inserted": [{"name": "Bad A", "count": 2}, {"name": "Bad B", "count": 1}],
        "removed": [{"name": "Orig A", "count": 2}, {"name": "Orig B", "count": 1}],
    },
}


class TestRunIds(unittest.TestCase):
    def test_parse_run_id(self):
        cases = [
            ("claude__card_text__2026-12-29", "main", "claude", "card_text", 0.0, None),
            ("pilot__deepseek__names_only__2026-12-29", "pilot", "deepseek", "names_only", 0.0, None),
            ("ablation__claude__card_text__t0p7__2026-12-29__rep2", "ablation", "claude", "card_text", 0.7, 2),
            ("ablation__claude__card_text__t0__2026-12-29__rep1", "ablation", "claude", "card_text", 0.0, 1),
            ("claude__card_text__2026-12-29__dryrun", "dryrun", None, None, 0.0, None),
            ("ablation__claude__card_text__t0p7__2026-12-29__dryrun__rep3", "dryrun", None, None, 0.0, None),
        ]
        for run_id, kind, model, prompt, temp, rep in cases:
            with self.subTest(run_id=run_id):
                info = ev.parse_run_id(run_id)
                self.assertEqual(
                    (info.kind, info.model, info.prompt, info.temperature, info.repeat),
                    (kind, model, prompt, temp, rep),
                )


class TestDeckMaths(unittest.TestCase):
    def test_multiset_jaccard(self):
        a = Counter({"x": 2, "y": 1})
        b = Counter({"x": 1, "z": 1})
        # min: x=1 -> 1 ; max: x=2, y=1, z=1 -> 4
        self.assertAlmostEqual(ev.multiset_jaccard(a, b), 0.25)
        self.assertEqual(ev.multiset_jaccard(a, a), 1.0)

    def test_apply_changes_one_copy_each_and_ignores_invalid_removal(self):
        before = Counter({"a": 2, "b": 1})
        after = ev.apply_changes(before, [
            {"remove": "A", "add": "C"},          # case-insensitive, one copy
            {"remove": "missing", "add": "D"},    # invalid removal is ignored, add still counted
        ])
        self.assertEqual(after, Counter({"a": 1, "b": 1, "c": 1, "d": 1}))

    def test_mana_curve_and_distances(self):
        idx = _Index({"one": 1, "seven": 7, "nine": 9})
        curve = ev.mana_curve(Counter({"one": 2, "seven": 1, "nine": 1, "unknown": 5}), idx)
        # unknown card ignored; 7 and 9 share the 7+ bucket
        self.assertEqual(curve, [0, 0.5, 0, 0, 0, 0, 0, 0.5])
        ref = [0, 1, 0, 0, 0, 0, 0, 0]
        self.assertAlmostEqual(ev.l1(curve, ref), 1.0)
        # moving 0.5 of mass from bucket 7 to bucket 1 costs 0.5 * 6
        self.assertAlmostEqual(ev.emd_1d(curve, ref), 3.0)

    def test_rank_biserial(self):
        self.assertEqual(ev.rank_biserial([1, 2, 3]), 1.0)
        self.assertEqual(ev.rank_biserial([-1, -2]), -1.0)
        self.assertIsNone(ev.rank_biserial([0, 0]))

    def test_reference_decks_meta_uses_same_class_and_excludes_itself(self):
        meta = {
            "D001": {"deck_id": "D001", "hero_class": "DRUID", "cards": []},
            "D002": {"deck_id": "D002", "hero_class": "DRUID", "cards": []},
            "D003": {"deck_id": "D003", "hero_class": "MAGE", "cards": []},
        }
        refs, level = ev.reference_decks(meta["D001"], meta)
        self.assertEqual(([d["deck_id"] for d in refs], level), (["D002"], "same_class_meta"))
        self.assertEqual(ev.reference_decks(meta["D003"], meta)[0], [])

    def test_reference_decks_prefers_archetype_when_present(self):
        meta = {
            "D001": {"deck_id": "D001", "hero_class": "DRUID", "archetype": "aggro", "cards": []},
            "D002": {"deck_id": "D002", "hero_class": "DRUID", "archetype": "control", "cards": []},
            "D003": {"deck_id": "D003", "hero_class": "DRUID", "archetype": "aggro", "cards": []},
        }
        self.assertEqual([d["deck_id"] for d in ev.reference_decks(meta["D001"], meta)[0]], ["D003"])

    def test_reference_decks_from_meta_variants(self):
        variants = ev.MetaVariants({
            "deck_archetypes": {"D001": "ramp", "D002": "solo"},
            "archetypes": {
                "ramp": {"hero_class": "DRUID", "variants": [
                    {"list_id": "a", "same_as": "D001", "cards": []},   # the deck itself: left out
                    {"list_id": "b", "same_as": None, "cards": []},
                    {"list_id": "c", "same_as": None, "cards": []}]},
                "solo": {"hero_class": "DRUID", "variants": [{"list_id": "d", "same_as": "D002", "cards": []}]},
                "other": {"hero_class": "MAGE", "variants": [{"list_id": "e", "same_as": None, "cards": []}]},
            },
        })
        meta = {"D001": {"deck_id": "D001", "hero_class": "DRUID", "cards": []},
                "D002": {"deck_id": "D002", "hero_class": "DRUID", "cards": []}}
        refs, level = ev.reference_decks(meta["D001"], meta, variants)
        self.assertEqual(([v["list_id"] for v in refs], level), (["b", "c"], "archetype"))
        # no other variant of its own archetype -> all class variants, except the deck itself
        refs, level = ev.reference_decks(meta["D002"], meta, variants)
        self.assertEqual((sorted(v["list_id"] for v in refs), level), (["a", "b", "c"], "class"))
        # random decks use the whole class
        refs, level = ev.reference_decks({"deck_id": "R001", "hero_class": "DRUID", "cards": []}, meta, variants)
        self.assertEqual((len(refs), level), (4, "class"))


class TestValidityMetrics(unittest.TestCase):
    def test_first_attempt_vs_final(self):
        rec = _rec(
            attempts=2,
            first_attempt_validation={"is_legal": False, "errors": ["x"], "hallucinated_cards": ["Fake Card"], "warnings": []},
            validation={"is_legal": True, "errors": [], "hallucinated_cards": [], "warnings": ["Start of Game condition broken"]},
        )
        m = ev.validity_metrics(rec)
        self.assertEqual((m["V1"], m["V2"], m["V3"], m["V4"], m["V6"], m["V7"]), (0, 1, 2, 1, 0, 1))

    def test_malformed_first_attempt_excluded_from_v4(self):
        rec = _rec(
            malformed_json_count=1,
            first_attempt_validation={"is_legal": False, "errors": ["Malformed JSON output: ..."],
                                      "hallucinated_cards": [], "warnings": []},
        )
        m = ev.validity_metrics(rec)
        self.assertIsNone(m["V4"])
        self.assertEqual(m["V6"], 1)


class TestCorruptedMetrics(unittest.TestCase):
    def test_corrupted_metrics(self):
        rec = _rec(
            changes=[{"remove": "Bad A", "add": "Orig A"}, {"remove": "Good", "add": "Other"}],
            analysis={"weaknesses": ["bad a is too slow", "bad b does nothing"]},
        )
        m = ev.corrupted_metrics(rec, CORRUPTED)
        self.assertAlmostEqual(m["W1"], 1 / 3)   # removed 1 of 3 planted copies
        self.assertAlmostEqual(m["W2"], 1 / 2)   # 1 of 2 removals was planted
        self.assertAlmostEqual(m["W3"], 1 / 3)   # restored 1 of 3 original copies
        self.assertAlmostEqual(m["W4"], 1.0)     # both planted names mentioned


class TestImprovementMetrics(unittest.TestCase):
    def test_card_stats_lookup_prefers_deck_then_overall_and_skips_low_sample(self):
        stats = ev.CardStats({"cards": [
            {"name": "A", "by_deck": {"D001": {"wr_drawn": 0.60, "low_sample": False}},
             "overall": {"wr_drawn": 0.50, "low_sample": False}},
            {"name": "B", "by_deck": {"D001": {"wr_drawn": 0.70, "low_sample": True}},
             "overall": {"wr_drawn": 0.55, "low_sample": False}},
            {"name": "C", "by_deck": {}, "overall": {"wr_drawn": 0.40, "low_sample": True}},
        ]})
        self.assertEqual(stats.wr("a", "D001"), 0.60)
        self.assertEqual(stats.wr("B", "D001"), 0.55)
        self.assertIsNone(stats.wr("C", "D001"))
        self.assertIsNone(stats.wr("missing", "D001"))

    def test_inclusion_rates_archetype_class_and_missing(self):
        stats = ev.CardStats({
            "decks": {"D001": {"inclusion_few_lists": False}, "D002": {"inclusion_few_lists": True}},
            "cards": [{"name": "Staple", "inclusion": {"by_deck": {"D001": {"rate": 0.9}},
                                                        "by_class": {"DRUID": {"rate": 0.4}}}}],
        })
        self.assertTrue(stats.has_inclusion)
        self.assertEqual(stats.incl("staple", "D001", "DRUID"), 0.9)   # archetype level
        self.assertEqual(stats.incl("Staple", "D002", "DRUID"), 0.4)   # few lists -> class level
        self.assertEqual(stats.incl("Staple", None, "DRUID"), 0.4)     # random deck -> class level
        self.assertEqual(stats.incl("Staple", "D001", "MAGE"), 0.9)
        self.assertEqual(stats.incl("Staple", None, "MAGE"), 0.0)      # missing class means 0
        self.assertEqual(stats.incl("Unplayed", "D001", "DRUID"), 0.0) # missing card means 0
        self.assertEqual((stats.inclusion_level("D001"), stats.inclusion_level("D002")), ("archetype", "class"))

    def test_improvement_metrics_on_corrupted_deck(self):
        meta = {"D001": {"deck_id": "D001", "hero_class": "DRUID",
                         "cards": [{"name": "Good", "count": 1}, {"name": "Orig A", "count": 2},
                                   {"name": "Orig B", "count": 1}]}}
        idx = _Index({"good": 1, "orig a": 2, "orig b": 3, "bad a": 7, "bad b": 7})
        stats = ev.CardStats({"cards": [
            {"name": "Orig A", "by_deck": {"D001": {"wr_drawn": 0.58}}, "overall": {}},
            {"name": "Bad A", "by_deck": {}, "overall": {"wr_drawn": 0.48}},
        ]})
        incl = ev.inclusion_rates(meta)
        rec = _rec(changes=[{"remove": "Bad A", "add": "Orig A"}])
        m = ev.improvement_metrics(rec, CORRUPTED, meta, idx, stats, incl)
        self.assertAlmostEqual(m["Q2"], 0.10)
        self.assertEqual((m["Q3"], m["Q4"]), (1.0, 1.0))
        self.assertAlmostEqual(m["I1"], 1.0)       # Orig A in 1/1 meta decks, Bad A in 0/1
        # before: J = 1/7 (only "Good" shared); after: shared Good 1 + Orig A 1 = 2, max-sum = 6
        self.assertAlmostEqual(m["S1"], 2 / 6 - 1 / 7)
        self.assertGreater(m["M1"], 0)              # curve moved towards the original

    def test_improvement_metrics_skipped_when_illegal(self):
        rec = _rec(changes=[{"remove": "Bad A", "add": "Orig A"}],
                   validation={"is_legal": False, "errors": ["x"], "hallucinated_cards": [], "warnings": []})
        m = ev.improvement_metrics(rec, CORRUPTED, {}, _Index({}), ev.CardStats({}), {})
        self.assertIsNone(m["Q2"])
        self.assertIsNone(m["S1"])


class TestAblation(unittest.TestCase):
    def test_ablation_consistency(self):
        def s(rep, changes):
            info = ev.parse_run_id(f"ablation__claude__card_text__t0p7__2026-12-29__rep{rep}")
            return ev.Suggestion(info, _rec(deck_id="D001", changes=changes), metrics={"V2": 1})

        same = [{"remove": "A", "add": "B"}]
        other = [{"remove": "A", "add": "C"}]
        rows = ev.ablation_summary([s(1, same), s(2, same), s(3, other)])
        t1 = next(r for r in rows if r["metric"] == "T1")
        # pairs: (1,2)=1.0, (1,3)=1/3, (2,3)=1/3  -> mean 5/9
        self.assertAlmostEqual(t1["value"], 5 / 9)
        self.assertEqual(t1["temperature"], 0.7)


class TestPairedTests(unittest.TestCase):
    def test_wilcoxon_and_mcnemar_run(self):
        sugg = []
        for i in range(6):
            for model, s1, v1 in (("a", 0.2 + i / 100, 1), ("b", -0.1, 0)):
                info = ev.parse_run_id(f"{model}__card_text__2026-12-29")
                sugg.append(ev.Suggestion(info, _rec(deck_id=f"D00{i}"), metrics={"S1": s1, "V1": v1}))
        rows = ev.paired_tests(sugg)
        tests = {(r["metric"], r["test"]) for r in rows if r["deck_set"] == "meta"}
        self.assertIn(("S1", "wilcoxon"), tests)
        self.assertIn(("V1", "mcnemar_exact"), tests)
        s1 = next(r for r in rows if r["metric"] == "S1" and r["deck_set"] == "meta")
        self.assertEqual(s1["effect_size"], 1.0)


if __name__ == "__main__":
    unittest.main()