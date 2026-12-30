"""Automated evaluation for Project A4 (R5 — Evaluation).

Implements the metrics defined in docs/metrics.md. Every metric is a small pure
function so it can be unit-tested and swapped when R1's final data arrives.

Inputs
  results/<run_id>/<deck_id>.json   suggestions written by src/pipeline.py
  data/decks.json                   meta decks (D###)
  data/corrupted_decks.json         corrupted decks (C###)
  data/random_decks.json            random legal decks (R###), optional
  data/cards.json                   card database (mana cost)
  data/card_stats.json              HSMonk card statistics (wr_drawn, inclusion rates)
  data/meta_variants.json           HSMonk meta lists per archetype (reference sets for S1/M1)

Outputs (written to --out, default results/eval/)
  per_suggestion.csv   one row per suggestion with every per-suggestion metric
  summary.csv          condition x deck set x metric (main runs only)
  ablation.csv         T1/T2 per model x prompt x temperature
  stats_tests.csv      paired Wilcoxon / McNemar tests between conditions
  human_ratings.csv    with --ratings: H-mean per condition and deck set, H-agree (alpha)
  figures/*.png        with --plots

Usage
  python -m src.evaluate
  python -m src.evaluate --results results --out results/eval --plots
  python -m src.evaluate --plots --ratings results/rating/ratings.csv \
      --ratings-key results/rating/PRIVATE_key.csv
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Placeholder until R1 adds an `archetype` field (docs/metrics.md, Section 9, item 2).
# When decks carry `archetype`, reference sets use it automatically.
ARCHETYPE_FIELD = "archetype"

CURVE_BUCKETS = 8  # costs 0..6 and 7+

MAIN_METRICS = [
    "V1", "V2", "V3", "V4", "V6", "V7",
    "W1", "W2", "W3", "W4",
    "Q2", "Q3", "Q4", "I1", "S1", "M1", "M1_emd",
    "E1_in", "E1_out", "E2",
]
PAIRED_CONTINUOUS = ["Q2", "I1", "S1", "M1", "W1"]
PAIRED_BINARY = ["V1", "V4"]


# --------------------------------------------------------------------------- run ids

@dataclass
class RunInfo:
    run_id: str
    kind: str  # "main" | "pilot" | "ablation" | "dryrun" | "unknown"
    model: str | None = None
    prompt: str | None = None
    temperature: float = 0.0
    repeat: int | None = None
    date: str | None = None


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TEMP_RE = re.compile(r"^t(\d+(?:p\d+)?)$")
_REP_RE = re.compile(r"^rep(\d+)$")


def parse_run_id(run_id: str) -> RunInfo:
    """Parse R3's run_id convention (docs/metrics.md, Section 5)."""
    parts = run_id.split("__")
    if any(p in ("dryrun",) for p in parts) or run_id.endswith("dryrun"):
        return RunInfo(run_id, "dryrun")
    kind = "main"
    if parts and parts[0] in ("pilot", "ablation"):
        kind = parts[0]
        parts = parts[1:]
    if len(parts) < 2:
        return RunInfo(run_id, "unknown")
    info = RunInfo(run_id, kind, model=parts[0], prompt=parts[1])
    for p in parts[2:]:
        if _DATE_RE.match(p):
            info.date = p
        elif m := _TEMP_RE.match(p):
            info.temperature = float(m.group(1).replace("p", "."))
        elif m := _REP_RE.match(p):
            info.repeat = int(m.group(1))
    return info


# --------------------------------------------------------------------------- data

def _norm(name: str) -> str:
    return " ".join(name.strip().lower().split())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_decks(paths: Iterable[Path]) -> dict[str, dict[str, Any]]:
    decks: dict[str, dict[str, Any]] = {}
    for p in paths:
        if p.exists():
            for d in load_json(p):
                decks[d["deck_id"]] = d
    return decks


def deck_set(deck_id: str) -> str:
    return {"D": "meta", "C": "corrupted", "R": "random"}.get(deck_id[:1], "other")


def deck_counter(deck: dict[str, Any]) -> Counter:
    c: Counter = Counter()
    for card in deck["cards"]:
        c[_norm(card["name"])] += int(card["count"])
    return c


class CardIndex:
    """Name -> mana cost, preferring Standard-legal printings (names repeat across sets)."""

    def __init__(self, cards: list[dict[str, Any]]):
        self.cost: dict[str, int] = {}
        for card in sorted(cards, key=lambda c: bool(c.get("is_standard"))):
            if card.get("name") is not None and card.get("cost") is not None:
                self.cost[_norm(card["name"])] = int(card["cost"])

    def cost_of(self, name: str) -> int | None:
        return self.cost.get(_norm(name))


class CardStats:
    """Lookup in data/card_stats.json (docs/metrics.md, Section 3.1)."""

    def __init__(self, stats: dict[str, Any]):
        self.by_name: dict[str, dict[str, Any]] = {}
        for entry in stats.get("cards", []):
            self.by_name[_norm(entry["name"])] = entry
        self.decks: dict[str, dict[str, Any]] = stats.get("decks", {}) or {}
        self.has_inclusion = any("inclusion" in e for e in self.by_name.values())

    def inclusion_level(self, deck_id: str | None) -> str:
        """'archetype' when the deck's archetype has enough lists, otherwise 'class' (docs/FORMATS.md, Section 4)."""
        if deck_id is None or deck_id not in self.decks or self.decks[deck_id].get("inclusion_few_lists"):
            return "class"
        return "archetype"

    def incl(self, name: str, deck_id: str | None, hero_class: str | None) -> float:
        """incl(c) from docs/metrics.md, Section 3.2. Missing card, deck or class means 0."""
        entry = self.by_name.get(_norm(name))
        if entry is None:
            return 0.0
        inc = entry.get("inclusion") or {}
        if self.inclusion_level(deck_id) == "archetype":
            return float(((inc.get("by_deck") or {}).get(deck_id) or {}).get("rate", 0.0))
        return float(((inc.get("by_class") or {}).get(hero_class or "") or {}).get("rate", 0.0))

    def wr(self, name: str, deck_id: str | None) -> float | None:
        entry = self.by_name.get(_norm(name))
        if entry is None:
            return None
        if deck_id is not None:
            per_deck = (entry.get("by_deck") or {}).get(deck_id)
            if per_deck and not per_deck.get("low_sample") and per_deck.get("wr_drawn") is not None:
                return float(per_deck["wr_drawn"])
        overall = entry.get("overall") or {}
        if not overall.get("low_sample") and overall.get("wr_drawn") is not None:
            return float(overall["wr_drawn"])
        return None


# --------------------------------------------------------------------------- deck maths

def apply_changes(before: Counter, changes: list[dict[str, str]]) -> Counter:
    """Apply LLM changes (one copy each) to a name multiset. Invalid removals are ignored."""
    after = before.copy()
    for ch in changes:
        rem, add = _norm(ch.get("remove", "")), _norm(ch.get("add", ""))
        if rem and after[rem] > 0:
            after[rem] -= 1
            if after[rem] == 0:
                del after[rem]
        if add:
            after[add] += 1
    return after


def change_counters(changes: list[dict[str, str]]) -> tuple[Counter, Counter]:
    removed = Counter(_norm(c["remove"]) for c in changes if c.get("remove"))
    added = Counter(_norm(c["add"]) for c in changes if c.get("add"))
    return removed, added


def multiset_jaccard(x: Counter, y: Counter) -> float:
    keys = set(x) | set(y)
    den = sum(max(x[k], y[k]) for k in keys)
    if den == 0:
        return 1.0
    return sum(min(x[k], y[k]) for k in keys) / den


def overlap(x: Counter, y: Counter) -> int:
    return sum((x & y).values())


def mana_curve(deck: Counter, index: CardIndex) -> list[float] | None:
    buckets = [0.0] * CURVE_BUCKETS
    known = 0
    for name, n in deck.items():
        cost = index.cost_of(name)
        if cost is None:
            continue
        buckets[min(cost, CURVE_BUCKETS - 1)] += n
        known += n
    if known == 0:
        return None
    return [b / known for b in buckets]


def l1(a: list[float], b: list[float]) -> float:
    return sum(abs(x - y) for x, y in zip(a, b))


def emd_1d(a: list[float], b: list[float]) -> float:
    """Earth Mover's Distance between two histograms on equally spaced bins."""
    total, cum = 0.0, 0.0
    for x, y in zip(a, b):
        cum += x - y
        total += abs(cum)
    return total


def mean_curve(curves: list[list[float]]) -> list[float]:
    return [statistics.fmean(col) for col in zip(*curves)]


# --------------------------------------------------------------------------- reference sets

class MetaVariants:
    """data/meta_variants.json (R1): the meta lists of every archetype (docs/FORMATS.md, Section 5)."""

    def __init__(self, data: dict[str, Any]):
        self.deck_archetypes: dict[str, str] = data.get("deck_archetypes", {}) or {}
        self.archetypes: dict[str, dict[str, Any]] = data.get("archetypes", {}) or {}

    def archetype_variants(self, deck_id: str) -> list[dict[str, Any]]:
        arch = self.archetypes.get(self.deck_archetypes.get(deck_id, ""), {})
        return [v for v in arch.get("variants", []) if v.get("same_as") != deck_id]

    def class_variants(self, hero_class: str, exclude_deck_id: str | None = None) -> list[dict[str, Any]]:
        return [v for a in self.archetypes.values() if a.get("hero_class") == hero_class
                for v in a.get("variants", []) if exclude_deck_id is None or v.get("same_as") != exclude_deck_id]


def reference_decks(
    deck: dict[str, Any],
    meta: dict[str, dict[str, Any]],
    variants: MetaVariants | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """M(d) from docs/metrics.md, Section 3.3, and the level it was taken from.

    corrupted -> the original meta deck                                   ("original")
    meta      -> other variants of the same archetype, the deck excluded  ("archetype")
                 or, if there are none, all variants of the class         ("class")
    random    -> all variants of the class                                ("class")
    Without meta_variants.json the other meta decks of the class are used ("same_class_meta").
    """
    kind = deck_set(deck["deck_id"])
    if kind == "corrupted":
        orig = meta.get(deck["corruption"]["original_deck_id"])
        return ([orig] if orig else []), "original"
    if variants is not None:
        if kind == "meta":
            refs = variants.archetype_variants(deck["deck_id"])
            if refs:
                return refs, "archetype"
            return variants.class_variants(deck.get("hero_class", ""), exclude_deck_id=deck["deck_id"]), "class"
        return variants.class_variants(deck.get("hero_class", "")), "class"
    group_key = ARCHETYPE_FIELD if deck.get(ARCHETYPE_FIELD) else "hero_class"
    refs = [
        m for m in meta.values()
        if m["deck_id"] != deck["deck_id"]
        and m.get(group_key) is not None
        and m.get(group_key) == deck.get(group_key)
        and m.get("hero_class") == deck.get("hero_class")
    ]
    return refs, "same_class_meta"


def inclusion_rates(meta: dict[str, dict[str, Any]]) -> dict[str, float]:
    """Fallback I1 definition when card_stats.json has no inclusion rates:
    share of our meta decks that include the card."""
    n = len(meta)
    counts: Counter = Counter()
    for d in meta.values():
        for name in deck_counter(d):
            counts[name] += 1
    return {k: v / n for k, v in counts.items()} if n else {}


# --------------------------------------------------------------------------- per-suggestion metrics

def validity_metrics(rec: dict[str, Any]) -> dict[str, Any]:
    final = rec.get("validation") or {}
    first = rec.get("first_attempt_validation") or final
    malformed = int(rec.get("malformed_json_count", 0) or 0)
    first_parse_failed = any(str(e).startswith("Malformed JSON") for e in first.get("errors", []))
    legal = bool(final.get("is_legal"))
    return {
        "V1": int(rec.get("attempts") == 1 and legal),
        "V2": int(legal),
        "V3": rec.get("attempts") if legal else None,
        # The validator lists non-existent and non-Standard cards in hallucinated_cards.
        "V4": None if first_parse_failed else int(bool(first.get("hallucinated_cards"))),
        "V6": int(malformed > 0),
        "V7": int(bool(final.get("warnings"))),
        "n_errors": len(final.get("errors", [])),
    }


def corrupted_metrics(rec: dict[str, Any], deck: dict[str, Any]) -> dict[str, Any]:
    corr = deck.get("corruption")
    if not corr:
        return {}
    inserted = Counter({_norm(c["name"]): int(c["count"]) for c in corr["inserted"]})
    originals = Counter({_norm(c["name"]): int(c["count"]) for c in corr["removed"]})
    removed, added = change_counters(rec.get("changes", []))
    n_removed = sum(removed.values())
    text = " ".join(rec.get("analysis", {}).get("weaknesses", [])).lower()
    mentioned = sum(1 for name in inserted if name in text)
    return {
        "W1": overlap(removed, inserted) / sum(inserted.values()),
        "W2": overlap(removed, inserted) / n_removed if n_removed else None,
        "W3": overlap(added, originals) / sum(originals.values()),
        "W4": mentioned / len(inserted),
    }


def improvement_metrics(
    rec: dict[str, Any],
    deck: dict[str, Any],
    meta: dict[str, dict[str, Any]],
    index: CardIndex,
    stats: CardStats,
    incl: dict[str, float],
    variants: MetaVariants | None = None,
) -> dict[str, Any]:
    """Q1-Q4, I1, S1, M1. Computed only for suggestions that ended legal."""
    out: dict[str, Any] = {k: None for k in ("Q2", "Q3", "Q4", "I1", "I1_level", "S1", "S1_ref", "M1", "M1_emd",
                                             "n_changes", "S1_excluded")}
    changes = rec.get("changes", [])
    out["n_changes"] = len(changes)
    if not (rec.get("validation") or {}).get("is_legal") or not changes:
        return out

    kind = deck_set(deck["deck_id"])
    stat_deck = deck["corruption"]["original_deck_id"] if kind == "corrupted" else (deck["deck_id"] if kind == "meta" else None)

    deltas, covered = [], 0
    for ch in changes:
        wa, wr_ = stats.wr(ch["add"], stat_deck), stats.wr(ch["remove"], stat_deck)
        if wa is not None and wr_ is not None:
            covered += 1
            deltas.append(wa - wr_)
    out["Q4"] = covered / len(changes)
    if deltas:
        out["Q2"] = statistics.fmean(deltas)
        out["Q3"] = sum(d > 0 for d in deltas) / len(deltas)

    if stats.has_inclusion:
        hero = deck.get("hero_class")
        out["I1"] = statistics.fmean(stats.incl(c["add"], stat_deck, hero) - stats.incl(c["remove"], stat_deck, hero)
                                     for c in changes)
        out["I1_level"] = stats.inclusion_level(stat_deck)
    else:
        out["I1"] = statistics.fmean(incl.get(_norm(c["add"]), 0.0) - incl.get(_norm(c["remove"]), 0.0) for c in changes)
        out["I1_level"] = "own_meta_decks"

    before = deck_counter(deck)
    after = apply_changes(before, changes)
    refs, level = reference_decks(deck, meta, variants)
    out["S1_ref"] = level
    if not refs:
        out["S1_excluded"] = 1
        return out
    ref_counters = [deck_counter(r) for r in refs]
    out["S1"] = max(multiset_jaccard(after, r) for r in ref_counters) - max(multiset_jaccard(before, r) for r in ref_counters)

    curves = [c for c in (mana_curve(r, index) for r in ref_counters) if c]
    cb, ca = mana_curve(before, index), mana_curve(after, index)
    if curves and cb and ca:
        ref = mean_curve(curves)
        out["M1"] = l1(cb, ref) - l1(ca, ref)
        out["M1_emd"] = emd_1d(cb, ref) - emd_1d(ca, ref)
    return out


def cost_metrics(rec: dict[str, Any]) -> dict[str, Any]:
    u = rec.get("usage") or {}
    return {"E1_in": u.get("input_tokens"), "E1_out": u.get("output_tokens"), "E2": u.get("cost_usd")}


# --------------------------------------------------------------------------- loading results

@dataclass
class Suggestion:
    info: RunInfo
    record: dict[str, Any]
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def deck_id(self) -> str:
        return self.record["deck_id"]

    @property
    def condition(self) -> tuple[str, str]:
        return (self.info.model or "?", self.info.prompt or "?")


def load_results(results_dir: Path) -> list[Suggestion]:
    out = []
    for path in sorted(results_dir.glob("*/*.json")):
        info = parse_run_id(path.parent.name)
        if info.kind in ("dryrun", "unknown"):
            continue
        rec = load_json(path)
        if not isinstance(rec, dict) or "deck_id" not in rec:
            continue
        out.append(Suggestion(info, rec))
    return out


def compute_all(
    suggestions: list[Suggestion],
    decks: dict[str, dict[str, Any]],
    index: CardIndex,
    stats: CardStats,
    variants: MetaVariants | None = None,
) -> None:
    meta = {k: v for k, v in decks.items() if deck_set(k) == "meta"}
    incl = inclusion_rates(meta)
    for s in suggestions:
        deck = decks.get(s.deck_id)
        m = validity_metrics(s.record)
        m.update(cost_metrics(s.record))
        if deck is not None:
            m.update(corrupted_metrics(s.record, deck))
            m.update(improvement_metrics(s.record, deck, meta, index, stats, incl, variants))
        s.metrics = m


# --------------------------------------------------------------------------- aggregation

def _mean(values: list[Any]) -> float | None:
    vals = [float(v) for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return statistics.fmean(vals) if vals else None


def summarize(suggestions: list[Suggestion]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str], list[Suggestion]] = defaultdict(list)
    for s in suggestions:
        if s.info.kind == "main":
            groups[(*s.condition, deck_set(s.deck_id))].append(s)
    rows = []
    for (model, prompt, dset), items in sorted(groups.items()):
        for metric in MAIN_METRICS:
            vals = [s.metrics.get(metric) for s in items]
            present = [v for v in vals if v is not None]
            if not present:
                continue
            rows.append({"model": model, "prompt": prompt, "deck_set": dset, "metric": metric,
                         "value": _mean(present), "n": len(present)})
        total_cost = sum(s.metrics.get("E2") or 0 for s in items)
        legal = sum(s.metrics.get("V2") or 0 for s in items)
        rows.append({"model": model, "prompt": prompt, "deck_set": dset, "metric": "E3",
                     "value": total_cost / legal if legal else None, "n": legal})
        class_ref = sum(1 for s in items if s.metrics.get("S1") is not None and s.metrics.get("S1_ref") == "class")
        rows.append({"model": model, "prompt": prompt, "deck_set": dset, "metric": "S1_class_reference",
                     "value": class_ref, "n": sum(1 for s in items if s.metrics.get("S1") is not None)})
        excluded = sum(1 for s in items if s.metrics.get("S1_excluded"))
        rows.append({"model": model, "prompt": prompt, "deck_set": dset, "metric": "S1_excluded",
                     "value": excluded, "n": len(items)})
    return rows


def violation_profile(suggestions: list[Suggestion]) -> list[dict[str, Any]]:
    """V5: counts of validator error types on the first attempt, per condition (main runs)."""
    # Order matters: the first matching pattern wins. Wording follows src/validator.py.
    patterns = {
        "malformed_json": r"^malformed json",
        "too_many_changes": r"too many changes|max allowed is 3",
        "not_in_deck": r"cannot remove .*(not in the deck|not present in the deck)",
        "unknown_card": r"hallucinated|non-existent|unknown card",
        "format": r"not legal in standard|invalid format",
        "class": r"class illegality|invalid hero_class",
        "copy_limit": r"too many copies|invalid copy count",
        "deck_size": r"deck has \d+ cards",
        "dk_runes": r"rune limit",
        "fabled": r"fabled",
    }
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for s in suggestions:
        if s.info.kind != "main":
            continue
        first = s.record.get("first_attempt_validation") or s.record.get("validation") or {}
        for err in first.get("errors", []):
            e = str(err).lower()
            hit = [k for k, p in patterns.items() if re.search(p, e)]
            counts[s.condition][hit[0] if hit else "other"] += 1
    return [{"model": m, "prompt": p, "error_type": k, "count": v}
            for (m, p), c in sorted(counts.items()) for k, v in sorted(c.items())]


def change_set(rec: dict[str, Any]) -> Counter:
    removed, added = change_counters(rec.get("changes", []))
    return Counter({f"-{k}": v for k, v in removed.items()}) + Counter({f"+{k}": v for k, v in added.items()})


def ablation_summary(suggestions: list[Suggestion]) -> list[dict[str, Any]]:
    """T1 (cross-run consistency) and T2 (quality variability), docs/metrics.md Section 5."""
    groups: dict[tuple[str, str, float, str], list[Suggestion]] = defaultdict(list)
    for s in suggestions:
        if s.info.kind == "ablation":
            groups[(*s.condition, s.info.temperature, s.deck_id)].append(s)
    per_cond: dict[tuple[str, str, float], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for (model, prompt, temp, _deck), reps in groups.items():
        if len(reps) < 2:
            continue
        sets = [change_set(r.record) for r in reps]
        per_cond[(model, prompt, temp)]["T1"].append(
            statistics.fmean(multiset_jaccard(a, b) for a, b in itertools.combinations(sets, 2)))
        for metric in ("V2", "Q2", "S1"):
            vals = [r.metrics.get(metric) for r in reps if r.metrics.get(metric) is not None]
            if len(vals) >= 2:
                per_cond[(model, prompt, temp)][f"T2_{metric}"].append(statistics.pstdev(vals))
    rows = []
    for (model, prompt, temp), metrics in sorted(per_cond.items()):
        for metric, vals in sorted(metrics.items()):
            rows.append({"model": model, "prompt": prompt, "temperature": temp, "metric": metric,
                         "value": statistics.fmean(vals), "n_decks": len(vals)})
    return rows


# --------------------------------------------------------------------------- statistics

def rank_biserial(diffs: list[float]) -> float | None:
    """Matched-pairs rank-biserial correlation (effect size for Wilcoxon)."""
    d = [x for x in diffs if x != 0]
    if not d:
        return None
    order = sorted(range(len(d)), key=lambda i: abs(d[i]))
    ranks = [0.0] * len(d)
    i = 0
    while i < len(order):  # average ranks for ties
        j = i
        while j + 1 < len(order) and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    pos = sum(r for r, x in zip(ranks, d) if x > 0)
    neg = sum(r for r, x in zip(ranks, d) if x < 0)
    return (pos - neg) / (pos + neg)


def paired_tests(suggestions: list[Suggestion]) -> list[dict[str, Any]]:
    from scipy.stats import binomtest, wilcoxon

    by_cond: dict[tuple[str, str], dict[str, Suggestion]] = defaultdict(dict)
    for s in suggestions:
        if s.info.kind == "main":
            by_cond[s.condition][s.deck_id] = s
    models = sorted({c[0] for c in by_cond})
    prompts = sorted({c[1] for c in by_cond})
    comparisons = []
    for p in prompts:
        for a, b in itertools.combinations(models, 2):
            comparisons.append((f"model:{a} vs {b} | prompt={p}", (a, p), (b, p)))
    for m in models:
        for a, b in itertools.combinations(prompts, 2):
            comparisons.append((f"prompt:{a} vs {b} | model={m}", (m, a), (m, b)))

    rows = []
    for label, ca, cb in comparisons:
        A, B = by_cond.get(ca, {}), by_cond.get(cb, {})
        shared = sorted(set(A) & set(B))
        for dset in ("meta", "corrupted", "random", "all"):
            ids = [d for d in shared if dset == "all" or deck_set(d) == dset]
            for metric in PAIRED_CONTINUOUS:
                pairs = [(A[d].metrics.get(metric), B[d].metrics.get(metric)) for d in ids]
                pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
                diffs = [x - y for x, y in pairs]
                if len([d for d in diffs if d != 0]) < 2:
                    continue
                res = wilcoxon([x for x, _ in pairs], [y for _, y in pairs], zero_method="wilcox")
                rows.append({"comparison": label, "deck_set": dset, "metric": metric, "test": "wilcoxon",
                             "n_pairs": len(pairs), "mean_a": _mean([x for x, _ in pairs]),
                             "mean_b": _mean([y for _, y in pairs]), "statistic": float(res.statistic),
                             "p_value": float(res.pvalue), "effect_size": rank_biserial(diffs)})
            for metric in PAIRED_BINARY:
                pairs = [(A[d].metrics.get(metric), B[d].metrics.get(metric)) for d in ids]
                pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
                b10 = sum(1 for x, y in pairs if x == 1 and y == 0)
                b01 = sum(1 for x, y in pairs if x == 0 and y == 1)
                if b10 + b01 == 0:
                    continue
                res = binomtest(b10, b10 + b01, 0.5)
                rows.append({"comparison": label, "deck_set": dset, "metric": metric, "test": "mcnemar_exact",
                             "n_pairs": len(pairs), "mean_a": _mean([x for x, _ in pairs]),
                             "mean_b": _mean([y for _, y in pairs]), "statistic": b10 - b01,
                             "p_value": float(res.pvalue), "effect_size": None})
    return rows


# --------------------------------------------------------------------------- human ratings

def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def human_rating_summary(ratings_csv: Path, key_csv: Path, expert: str | None = None) -> list[dict[str, Any]]:
    """H-mean (per condition and deck set) and H-agree (docs/metrics.md, Section 6).

    ratings_csv columns: item_id, rater, H1, H2, H3   (scripts/make_rating_sheet.py merge)
    key_csv columns:     item_id, run_id, deck_id     (results/rating/PRIVATE_key.csv)
    expert:              optional rater reported separately, with a Spearman correlation to the others
                         (not used in the current design: all raters are Hearthstone players)
    """
    import krippendorff
    from scipy.stats import spearmanr

    key = {r["item_id"]: r for r in read_csv(key_csv)}
    ratings = [r for r in read_csv(ratings_csv) if r["item_id"] in key]
    team = [r for r in ratings if r["rater"] != expert]
    exp = [r for r in ratings if expert and r["rater"] == expert]

    def cond(item_id: str) -> tuple[str, str]:
        info = parse_run_id(key[item_id]["run_id"])
        return (info.model or "?", info.prompt or "?")

    rows: list[dict[str, Any]] = []
    for crit in ("H1", "H2", "H3"):
        raters = sorted({r["rater"] for r in team})
        items = sorted({r["item_id"] for r in team})
        if len(raters) > 1 and items:
            matrix = [[math.nan] * len(items) for _ in raters]
            for r in team:
                if r.get(crit):
                    matrix[raters.index(r["rater"])][items.index(r["item_id"])] = float(r[crit])
            alpha = krippendorff.alpha(reliability_data=matrix, level_of_measurement="ordinal")
            rows.append({"group": "team", "model": "all", "prompt": "all", "metric": f"{crit}_alpha",
                         "value": float(alpha), "n": len(items)})

        for group, subset in (("team", team), ("expert", exp)):
            per_cond: dict[tuple[str, str, str], list[float]] = defaultdict(list)
            for r in subset:
                if r.get(crit):
                    m, p = cond(r["item_id"])
                    per_cond[(m, p, "all")].append(float(r[crit]))
                    per_cond[(m, p, deck_set(key[r["item_id"]]["deck_id"]))].append(float(r[crit]))
            for (m, p, dset), vals in sorted(per_cond.items()):
                rows.append({"group": group, "model": m, "prompt": p, "deck_set": dset, "metric": f"{crit}_mean",
                             "value": statistics.fmean(vals), "n": len(vals)})

        if exp:
            team_mean: dict[str, list[float]] = defaultdict(list)
            for r in team:
                if r.get(crit):
                    team_mean[r["item_id"]].append(float(r[crit]))
            pairs = [(statistics.fmean(team_mean[r["item_id"]]), float(r[crit]))
                     for r in exp if r.get(crit) and team_mean.get(r["item_id"])]
            if len(pairs) >= 3:
                rho, p_value = spearmanr([a for a, _ in pairs], [b for _, b in pairs])
                rows.append({"group": "expert_vs_team", "model": "all", "prompt": "all",
                             "metric": f"{crit}_spearman", "value": float(rho), "p_value": float(p_value),
                             "n": len(pairs)})
    return rows


# --------------------------------------------------------------------------- output

def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def per_suggestion_rows(suggestions: list[Suggestion]) -> list[dict[str, Any]]:
    rows = []
    for s in suggestions:
        row = {"run_id": s.info.run_id, "kind": s.info.kind, "model": s.info.model, "prompt": s.info.prompt,
               "temperature": s.info.temperature, "repeat": s.info.repeat, "deck_id": s.deck_id,
               "deck_set": deck_set(s.deck_id)}
        row.update(s.metrics)
        rows.append(row)
    return rows


def make_plots(summary: list[dict[str, Any]], out_dir: Path,
               ablation: list[dict[str, Any]] | None = None,
               human: list[dict[str, Any]] | None = None) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    panels = [
        ("validity", ["V1", "V2", "V4"], "all"),
        ("corrupted_detection", ["W1", "W2", "W3", "W4"], "corrupted"),
        ("improvement_meta", ["Q2", "I1", "S1", "M1"], "meta"),
    ]
    conds = sorted({(r["model"], r["prompt"]) for r in summary})
    for name, metrics, dset in panels:
        fig, ax = plt.subplots(figsize=(6.5, 3.2))
        width = 0.8 / max(len(conds), 1)
        for i, cond in enumerate(conds):
            vals = []
            for m in metrics:
                rel = [r for r in summary if (r["model"], r["prompt"]) == cond and r["metric"] == m
                       and (dset == "all" or r["deck_set"] == dset)]
                vals.append(_mean([r["value"] for r in rel]) or 0.0)
            ax.bar([j + i * width for j in range(len(metrics))], vals, width, label=f"{cond[0]} / {cond[1]}")
        ax.set_xticks([j + width * (len(conds) - 1) / 2 for j in range(len(metrics))])
        ax.set_xticklabels(metrics)
        ax.axhline(0, color="black", linewidth=0.6)
        ax.set_title(f"{name.replace('_', ' ')} ({dset} decks)")
        ax.legend(fontsize=7, frameon=False)
        fig.tight_layout()
        fig.savefig(out_dir / f"{name}.png", dpi=200)
        plt.close(fig)

    if ablation:
        t1 = [r for r in ablation if r["metric"] == "T1"]
        conds = sorted({(r["model"], r["prompt"]) for r in t1})
        temps = sorted({r["temperature"] for r in t1})
        if conds and temps:
            fig, ax = plt.subplots(figsize=(5.5, 3.6))
            width = 0.8 / len(temps)
            for i, t in enumerate(temps):
                vals = [next((r["value"] for r in t1 if (r["model"], r["prompt"]) == c and r["temperature"] == t), 0.0)
                        for c in conds]
                ax.bar([j + i * width for j in range(len(conds))], vals, width, label=f"temperature {t:g}")
            ax.set_xticks([j + width * (len(temps) - 1) / 2 for j in range(len(conds))])
            ax.set_xticklabels([f"{m}\n{p}" for m, p in conds], fontsize=8)
            ax.set_ylim(0, 1)
            ax.set_ylabel("T1 (mean pairwise Jaccard)")
            ax.set_title("Cross-run consistency of suggested changes")
            ax.legend(fontsize=7, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=len(temps))
            fig.tight_layout()
            fig.savefig(out_dir / "ablation_consistency.png", dpi=200)
            plt.close(fig)

    if human:
        means = [r for r in human if r["metric"].endswith("_mean") and r.get("deck_set", "all") == "all"]
        conds = sorted({(r["model"], r["prompt"]) for r in means})
        crits = ["H1", "H2", "H3"]
        if conds:
            fig, ax = plt.subplots(figsize=(6.5, 4.0))
            groups = [g for g in ("team", "expert") if any(r["group"] == g for r in means)]
            series = [(c, g) for c in conds for g in groups]
            width = 0.8 / len(series)
            palette = plt.get_cmap("tab10")
            for i, (c, g) in enumerate(series):
                vals = [next((r["value"] for r in means if (r["model"], r["prompt"]) == c and r["group"] == g
                              and r["metric"] == f"{k}_mean"), 0.0) for k in crits]
                color = palette(conds.index(c))  # same colour per condition, expert hatched
                ax.bar([j + i * width for j in range(len(crits))], vals, width, color=color,
                       alpha=0.55 if g == "expert" else 1.0, edgecolor=color,
                       hatch="//" if g == "expert" else None, label=f"{c[0]} / {c[1]} ({g})")
            ax.set_xticks([j + width * (len(series) - 1) / 2 for j in range(len(crits))])
            ax.set_xticklabels(crits)
            ax.set_ylim(1, 5)
            ax.set_ylabel("mean score (1-5)")
            ax.set_title("Human ratings (team solid, expert hatched)")
            ax.legend(fontsize=6, frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.12))
            fig.tight_layout()
            fig.savefig(out_dir / "human_ratings.png", dpi=200)
            plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compute Project A4 evaluation metrics (docs/metrics.md).")
    ap.add_argument("--results", type=Path, default=ROOT / "results")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "eval")
    ap.add_argument("--decks", type=Path, nargs="*",
                    default=[DATA / "decks.json", DATA / "corrupted_decks.json", DATA / "random_decks.json"])
    ap.add_argument("--cards", type=Path, default=DATA / "cards.json")
    ap.add_argument("--card-stats", type=Path, default=DATA / "card_stats.json")
    ap.add_argument("--meta-variants", type=Path, default=DATA / "meta_variants.json")
    ap.add_argument("--ratings", type=Path, default=None, help="Human ratings CSV (item_id, rater, H1, H2, H3)")
    ap.add_argument("--ratings-key", type=Path, default=None, help="Hidden key CSV (item_id, run_id, deck_id)")
    ap.add_argument("--expert", default=None,
                    help="optional: report one rater separately (not used in the current design)")
    ap.add_argument("--plots", action="store_true", help="Write figures to <out>/figures")
    ap.add_argument("--no-stats", action="store_true", help="Skip statistical tests")
    args = ap.parse_args(argv)

    decks = load_decks(args.decks)
    index = CardIndex(load_json(args.cards))
    stats = CardStats(load_json(args.card_stats)) if args.card_stats.exists() else CardStats({})
    variants = MetaVariants(load_json(args.meta_variants)) if args.meta_variants.exists() else None
    suggestions = load_results(args.results)
    if not suggestions:
        print(f"No suggestions found under {args.results} (dry-run and unknown runs are skipped).")
        return 1
    compute_all(suggestions, decks, index, stats, variants)

    summary = summarize(suggestions)
    write_csv(args.out / "per_suggestion.csv", per_suggestion_rows(suggestions))
    write_csv(args.out / "summary.csv", summary)
    write_csv(args.out / "violation_profile.csv", violation_profile(suggestions))
    ablation = ablation_summary(suggestions)
    write_csv(args.out / "ablation.csv", ablation)
    if not args.no_stats:
        write_csv(args.out / "stats_tests.csv", paired_tests(suggestions))
    human = None
    if args.ratings and args.ratings_key:
        human = human_rating_summary(args.ratings, args.ratings_key, expert=args.expert)
        write_csv(args.out / "human_ratings.csv", human)
    if args.plots:
        make_plots(summary, args.out / "figures", ablation=ablation, human=human)

    kinds = Counter(s.info.kind for s in suggestions)
    print(f"Evaluated {len(suggestions)} suggestions ({dict(kinds)}). Output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())