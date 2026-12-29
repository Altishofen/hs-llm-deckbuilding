"""Unit tests for src/evaluate.py (R5). Expected values are computed by hand."""
from collections import Counter

import pytest

from src import evaluate as ev


# --------------------------------------------------------------------------- run ids

@pytest.mark.parametrize(
    "run_id, kind, model, prompt, temp, rep",
    [
        ("claude__card_text__2026-12-29", "main", "claude", "card_text", 0.0, None),
        ("pilot__deepseek__names_only__2026-12-29", "pilot", "deepseek", "names_only", 0.0, None),
        ("ablation__claude__card_text__t0p7__2026-12-29__rep2", "ablation", "claude", "card_text", 0.7, 2),
        ("ablation__claude__card_text__t0__2026-12-29__rep1", "ablation", "claude", "card_text", 0.0, 1),
        ("claude__card_text__2026-12-29__dryrun", "dryrun", None, None, 0.0, None),
    ],
)
def test_parse_run_id(run_id, kind, model, prompt, temp, rep):
    info = ev.parse_run_id(run_id)
    assert (info.kind, info.model, info.prompt, info.temperature, info.repeat) == (kind, model, prompt, temp, rep)


# --------------------------------------------------------------------------- deck maths

def test_multiset_jaccard():
    a = Counter({"x": 2, "y": 1})
    b = Counter({"x": 1, "z": 1})
    # min: x=1 -> 1 ; max: x=2, y=1, z=1 -> 4
    assert ev.multiset_jaccard(a, b) == pytest.approx(0.25)
    assert ev.multiset_jaccard(a, a) == 1.0


def test_apply_changes_one_copy_each_and_ignores_invalid_removal():
    before = Counter({"a": 2, "b": 1})
    after = ev.apply_changes(before, [
        {"remove": "A", "add": "C"},          # case-insensitive, one copy
        {"remove": "missing", "add": "D"},    # invalid removal is ignored, add still counted
    ])
    assert after == Counter({"a": 1, "b": 1, "c": 1, "d": 1})


class _Index(ev.CardIndex):
    def __init__(self, costs):
        self.cost = costs


def test_mana_curve_and_distances():
    idx = _Index({"one": 1, "seven": 7, "nine": 9})
    curve = ev.mana_curve(Counter({"one": 2, "seven": 1, "nine": 1, "unknown": 5}), idx)
    # unknown card ignored; 7 and 9 share the 7+ bucket
    assert curve == [0, 0.5, 0, 0, 0, 0, 0, 0.5]
    ref = [0, 1, 0, 0, 0, 0, 0, 0]
    assert ev.l1(curve, ref) == pytest.approx(1.0)
    # moving 0.5 of mass from bucket 7 to bucket 1 costs 0.5 * 6
    assert ev.emd_1d(curve, ref) == pytest.approx(3.0)


def test_rank_biserial():
    assert ev.rank_biserial([1, 2, 3]) == 1.0
    assert ev.rank_biserial([-1, -2]) == -1.0
    assert ev.rank_biserial([0, 0]) is None


# --------------------------------------------------------------------------- per-suggestion metrics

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


def test_validity_metrics_first_attempt_vs_final():
    rec = _rec(
        attempts=2,
        first_attempt_validation={"is_legal": False, "errors": ["x"], "hallucinated_cards": ["Fake Card"], "warnings": []},
        validation={"is_legal": True, "errors": [], "hallucinated_cards": [], "warnings": ["Start of Game condition broken"]},
    )
    m = ev.validity_metrics(rec)
    assert (m["V1"], m["V2"], m["V3"], m["V4"], m["V6"], m["V7"]) == (0, 1, 2, 1, 0, 1)


def test_validity_metrics_malformed_first_attempt_excluded_from_v4():
    rec = _rec(
        malformed_json_count=1,
        first_attempt_validation={"is_legal": False, "errors": ["Malformed JSON output: ..."], "hallucinated_cards": [], "warnings": []},
    )
    m = ev.validity_metrics(rec)
    assert m["V4"] is None and m["V6"] == 1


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


def test_corrupted_metrics():
    rec = _rec(
        changes=[
            {"remove": "Bad A", "add": "Orig A"},
            {"remove": "Good", "add": "Other"},
        ],
        analysis={"weaknesses": ["bad a is too slow", "bad b does nothing"]},
    )
    m = ev.corrupted_metrics(rec, CORRUPTED)
    assert m["W1"] == pytest.approx(1 / 3)   # removed 1 of 3 planted copies
    assert m["W2"] == pytest.approx(1 / 2)   # 1 of 2 removals was planted
    assert m["W3"] == pytest.approx(1 / 3)   # restored 1 of 3 original copies
    assert m["W4"] == pytest.approx(1.0)     # both planted names mentioned


def test_card_stats_lookup_prefers_deck_then_overall_and_skips_low_sample():
    stats = ev.CardStats({"cards": [
        {"name": "A", "by_deck": {"D001": {"wr_drawn": 0.60, "low_sample": False}}, "overall": {"wr_drawn": 0.50, "low_sample": False}},
        {"name": "B", "by_deck": {"D001": {"wr_drawn": 0.70, "low_sample": True}}, "overall": {"wr_drawn": 0.55, "low_sample": False}},
        {"name": "C", "by_deck": {}, "overall": {"wr_drawn": 0.40, "low_sample": True}},
    ]})
    assert stats.wr("a", "D001") == 0.60
    assert stats.wr("B", "D001") == 0.55
    assert stats.wr("C", "D001") is None
    assert stats.wr("missing", "D001") is None


def test_improvement_metrics_on_corrupted_deck():
    meta = {"D001": {"deck_id": "D001", "hero_class": "DRUID",
                     "cards": [{"name": "Good", "count": 1}, {"name": "Orig A", "count": 2}, {"name": "Orig B", "count": 1}]}}
    idx = _Index({"good": 1, "orig a": 2, "orig b": 3, "bad a": 7, "bad b": 7})
    stats = ev.CardStats({"cards": [
        {"name": "Orig A", "by_deck": {"D001": {"wr_drawn": 0.58}}, "overall": {}},
        {"name": "Bad A", "by_deck": {}, "overall": {"wr_drawn": 0.48}},
    ]})
    incl = ev.inclusion_rates(meta)
    rec = _rec(changes=[{"remove": "Bad A", "add": "Orig A"}])
    m = ev.improvement_metrics(rec, CORRUPTED, meta, idx, stats, incl)
    assert m["Q2"] == pytest.approx(0.10)
    assert m["Q3"] == 1.0 and m["Q4"] == 1.0
    assert m["I1"] == pytest.approx(1.0)       # Orig A in 1/1 meta decks, Bad A in 0/1
    # before: J = 1/7 (only "Good" shared); after: shared Good 1 + Orig A 1 = 2, max-sum = 6
    assert m["S1"] == pytest.approx(2 / 6 - 1 / 7)
    assert m["M1"] > 0                         # curve moved towards the original


def test_improvement_metrics_skipped_when_illegal():
    rec = _rec(changes=[{"remove": "Bad A", "add": "Orig A"}],
               validation={"is_legal": False, "errors": ["x"], "hallucinated_cards": [], "warnings": []})
    m = ev.improvement_metrics(rec, CORRUPTED, {}, _Index({}), ev.CardStats({}), {})
    assert m["Q2"] is None and m["S1"] is None


def test_reference_decks_meta_uses_same_class_and_excludes_itself():
    meta = {
        "D001": {"deck_id": "D001", "hero_class": "DRUID", "cards": []},
        "D002": {"deck_id": "D002", "hero_class": "DRUID", "cards": []},
        "D003": {"deck_id": "D003", "hero_class": "MAGE", "cards": []},
    }
    assert [d["deck_id"] for d in ev.reference_decks(meta["D001"], meta)] == ["D002"]
    assert ev.reference_decks(meta["D003"], meta) == []


# --------------------------------------------------------------------------- ablation

def test_ablation_consistency():
    def s(rep, changes):
        info = ev.parse_run_id(f"ablation__claude__card_text__t0p7__2026-12-29__rep{rep}")
        return ev.Suggestion(info, _rec(deck_id="D001", changes=changes), metrics={"V2": 1})

    same = [{"remove": "A", "add": "B"}]
    other = [{"remove": "A", "add": "C"}]
    rows = ev.ablation_summary([s(1, same), s(2, same), s(3, other)])
    t1 = next(r for r in rows if r["metric"] == "T1")
    # pairs: (1,2)=1.0, (1,3)=1/3, (2,3)=1/3  -> mean 5/9
    assert t1["value"] == pytest.approx(5 / 9)
    assert t1["temperature"] == 0.7
