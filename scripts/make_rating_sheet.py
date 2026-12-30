"""Blind human rating sheets for Project A4 (R5 — Evaluation, docs/metrics.md Section 6).

Two sub-commands:

  make   Build one shuffled rating sheet per rater from the main runs in results/.
         Raters are Hearthstone players recruited by R4 (the 4 other team members
         do not know the game and do not rate). Only a deck-level subset is rated:
         every corrupted (C###) and random (R###) deck plus --meta-sample meta decks
         (D###), each with ALL its conditions, so paired comparisons stay valid.
         Every selected suggestion goes to --per-item raters (balanced load).
         Model, prompt and run_id are hidden: they only appear in the private key file.
         Calibration items are taken from pilot runs, so raters never discuss
         an item they will rate for real.

  merge  Combine the filled-in sheets into one ratings.csv for src/evaluate.py.

Usage
  python scripts/make_rating_sheet.py make --raters Musab Rater2 Rater3 Rater4 --meta-sample 10
  python scripts/make_rating_sheet.py merge results/rating/filled/*.csv

Outputs of `make` (default results/rating/):
  sheets/ratings_<rater>.csv   one sheet per rater, import into Google Sheets
  calibration.csv              5 calibration items (not counted)
  PRIVATE_key.csv              item_id -> run_id, deck_id   (do NOT share before rating ends)
  assignment.csv               item_id -> rater

Raters fill the columns H1, H2, H3 (integers 1-5) and optionally `comment`.
See docs/rating_guidelines.md for the criteria.
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import evaluate as ev  # noqa: E402

OUT = ROOT / "results" / "rating"
SHEET_FIELDS = [
    "item_id", "deck_name", "hero_class", "deck_list", "final_deck_legal",
    "strategy_summary", "synergies", "weaknesses", "proposed_changes",
    "H1", "H2", "H3", "comment",
]
SCORE_FIELDS = ("H1", "H2", "H3")


# --------------------------------------------------------------------------- rendering

def render_deck(deck: dict[str, Any], index: ev.CardIndex) -> str:
    """'2x Fireball (4)' lines sorted by mana cost, then name."""
    rows = []
    for card in deck["cards"]:
        cost = index.cost_of(card["name"])
        rows.append((cost if cost is not None else 99, card["name"], int(card["count"])))
    rows.sort()
    return "\n".join(f"{n}x {name} ({cost if cost != 99 else '?'})" for cost, name, n in rows)


def render_changes(changes: list[dict[str, str]]) -> str:
    if not changes:
        return "(no changes proposed)"
    return "\n".join(f"- {c.get('remove', '?')}  ->  + {c.get('add', '?')}: {c.get('reason', '').strip()}"
                     for c in changes)


def sheet_row(item_id: str, s: ev.Suggestion, deck: dict[str, Any], index: ev.CardIndex) -> dict[str, str]:
    analysis = s.record.get("analysis") or {}
    return {
        "item_id": item_id,
        "deck_name": deck.get("name", ""),
        "hero_class": deck.get("hero_class", ""),
        "deck_list": render_deck(deck, index),
        "final_deck_legal": "yes" if (s.record.get("validation") or {}).get("is_legal") else "no",
        "strategy_summary": analysis.get("strategy_summary", ""),
        "synergies": "\n".join(f"- {x}" for x in analysis.get("synergies", [])),
        "weaknesses": "\n".join(f"- {x}" for x in analysis.get("weaknesses", [])),
        "proposed_changes": render_changes(s.record.get("changes", [])),
        "H1": "", "H2": "", "H3": "", "comment": "",
    }


# --------------------------------------------------------------------------- assignment

def assign(item_ids: list[str], raters: list[str], per_item: int, rng: random.Random) -> dict[str, list[str]]:
    """Give every item to `per_item` distinct raters, keeping loads within 1 of each other."""
    if per_item > len(raters):
        raise ValueError(f"--per-item {per_item} > number of raters {len(raters)}")
    load: Counter = Counter({r: 0 for r in raters})
    out: dict[str, list[str]] = {}
    for item in item_ids:
        order = sorted(raters, key=lambda r: (load[r], rng.random()))
        chosen = order[:per_item]
        for r in chosen:
            load[r] += 1
        out[item] = chosen
    return out


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def pick_calibration(pilots: list[ev.Suggestion], main: list[ev.Suggestion], n: int,
                     rng: random.Random) -> tuple[list[ev.Suggestion], bool]:
    """Prefer pilot items (never rated for real); spread them over conditions."""
    pool, from_pilot = (pilots, True) if pilots else (main, False)
    by_cond: dict[tuple[str, str], list[ev.Suggestion]] = {}
    for s in pool:
        by_cond.setdefault(s.condition, []).append(s)
    for items in by_cond.values():
        rng.shuffle(items)
    picked: list[ev.Suggestion] = []
    while len(picked) < n and any(by_cond.values()):
        for cond in sorted(by_cond):
            if by_cond[cond] and len(picked) < n:
                picked.append(by_cond[cond].pop())
    return picked, from_pilot


# --------------------------------------------------------------------------- commands

def select_decks(deck_ids: list[str], meta_sample: int | None, rng: random.Random) -> set[str]:
    """All corrupted and random decks + `meta_sample` meta decks (None = all meta decks)."""
    meta = sorted(d for d in deck_ids if ev.deck_set(d) == "meta")
    other = {d for d in deck_ids if ev.deck_set(d) != "meta"}
    if meta_sample is None or meta_sample >= len(meta):
        return other | set(meta)
    return other | set(rng.sample(meta, meta_sample))


def cmd_make(args: argparse.Namespace) -> int:
    rng = random.Random(args.seed)
    decks = ev.load_decks(args.decks)
    index = ev.CardIndex(ev.load_json(args.cards))
    all_sugg = ev.load_results(args.results)
    main = [s for s in all_sugg if s.info.kind == "main" and s.deck_id in decks]
    pilots = [s for s in all_sugg if s.info.kind == "pilot" and s.deck_id in decks]
    if not main:
        print(f"No main-run suggestions found under {args.results}.")
        return 1

    raters = list(dict.fromkeys(args.raters))
    if args.expert in raters:
        raters.remove(args.expert)

    selected = select_decks(sorted({s.deck_id for s in main}), None if args.all_decks else args.meta_sample, rng)
    main = [s for s in main if s.deck_id in selected]
    conds = sorted({s.condition for s in main})
    incomplete = sorted(d for d in selected if sum(1 for s in main if s.deck_id == d) < len(conds))
    if incomplete:
        print(f"WARNING: {len(incomplete)} selected deck(s) miss a condition: {', '.join(incomplete)}")

    rng.shuffle(main)
    width = len(str(len(main)))
    items = {f"I{i + 1:0{width}d}": s for i, s in enumerate(main)}
    assignment = assign(list(items), raters, args.per_item, rng)

    out: Path = args.out
    key_rows = [{"item_id": i, "run_id": s.info.run_id, "deck_id": s.deck_id,
                 "model": s.info.model, "prompt": s.info.prompt} for i, s in items.items()]
    write_csv(out / "PRIVATE_key.csv", ["item_id", "run_id", "deck_id", "model", "prompt"], key_rows)
    write_csv(out / "assignment.csv", ["item_id", "rater"],
              [{"item_id": i, "rater": r} for i, rs in assignment.items() for r in rs]
              + ([{"item_id": i, "rater": args.expert} for i in items] if args.expert else []))

    per_rater: dict[str, list[str]] = {r: [] for r in raters}
    for item, rs in assignment.items():
        for r in rs:
            per_rater[r].append(item)
    if args.expert:
        per_rater[args.expert] = list(items)
    for rater, ids in per_rater.items():
        ids = ids[:]
        rng.shuffle(ids)  # a different order for every rater
        rows = [sheet_row(i, items[i], decks[items[i].deck_id], index) for i in ids]
        write_csv(out / "sheets" / f"ratings_{rater}.csv", SHEET_FIELDS, rows)

    calib, from_pilot = pick_calibration(pilots, main, args.calibration, rng)
    calib_rows = [sheet_row(f"CAL{i + 1}", s, decks[s.deck_id], index) for i, s in enumerate(calib)]
    write_csv(out / "calibration.csv", SHEET_FIELDS, calib_rows)

    by_set = Counter(ev.deck_set(d) for d in selected)
    print(f"Decks: {dict(by_set)} x {len(conds)} conditions = {len(items)} items, "
          f"{args.per_item} raters each, expert: {args.expert or '-'}")
    for rater, ids in per_rater.items():
        print(f"  {rater}: {len(ids)} items")
    print(f"Calibration: {len(calib)} items from {'pilot runs' if from_pilot else 'MAIN runs'}"
          + ("" if from_pilot else " (WARNING: no pilot runs found, calibration items will also be rated for real)"))
    print(f"Output: {out}\nKeep PRIVATE_key.csv to yourself until all ratings are in.")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    rows, problems = [], []
    for path in args.files:
        path = Path(path)
        stem = path.stem
        rater = stem[len("ratings_"):] if stem.startswith("ratings_") else stem
        with path.open(encoding="utf-8-sig") as f:
            for line_no, r in enumerate(csv.DictReader(f), start=2):
                scores = {}
                for k in SCORE_FIELDS:
                    v = (r.get(k) or "").strip()
                    if v == "":
                        problems.append(f"{path.name}:{line_no} {r.get('item_id')} missing {k}")
                        scores[k] = ""
                    elif v not in {"1", "2", "3", "4", "5"}:
                        problems.append(f"{path.name}:{line_no} {r.get('item_id')} {k}={v!r} is not 1-5")
                        scores[k] = ""
                    else:
                        scores[k] = v
                rows.append({"item_id": r["item_id"], "rater": rater, **scores, "comment": r.get("comment", "")})
    write_csv(args.out, ["item_id", "rater", *SCORE_FIELDS, "comment"], rows)
    print(f"{len(rows)} ratings from {len(args.files)} sheets -> {args.out}")
    if problems:
        print(f"{len(problems)} problem(s) (left empty in the output):")
        for p in problems[:50]:
            print("  -", p)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blind human rating sheets (docs/metrics.md, Section 6).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    mk = sub.add_parser("make", help="build rating sheets from results/")
    mk.add_argument("--raters", nargs="+", required=True, help="rater names (Hearthstone players)")
    mk.add_argument("--per-item", type=int, default=3, help="raters per item (default 3)")
    mk.add_argument("--meta-sample", type=int, default=10,
                    help="number of meta decks to rate; all corrupted and random decks are always rated (default 10)")
    mk.add_argument("--all-decks", action="store_true", help="rate every deck (ignores --meta-sample)")
    mk.add_argument("--expert", default=None,
                    help="optional: a rater who rates every selected item (not used in the current design)")
    mk.add_argument("--calibration", type=int, default=5, help="number of calibration items (default 5)")
    mk.add_argument("--seed", type=int, default=2026)
    mk.add_argument("--results", type=Path, default=ROOT / "results")
    mk.add_argument("--decks", type=Path, nargs="*",
                    default=[ev.DATA / "decks.json", ev.DATA / "corrupted_decks.json", ev.DATA / "random_decks.json"])
    mk.add_argument("--cards", type=Path, default=ev.DATA / "cards.json")
    mk.add_argument("--out", type=Path, default=OUT)
    mk.set_defaults(func=cmd_make)

    mg = sub.add_parser("merge", help="combine filled sheets into ratings.csv")
    mg.add_argument("files", nargs="+", help="filled sheets named ratings_<rater>.csv")
    mg.add_argument("--out", type=Path, default=OUT / "ratings.csv")
    mg.set_defaults(func=cmd_merge)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
