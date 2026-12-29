"""Build data/corrupted_decks.json from the hand-written corruption spec.

Usage:
    python scripts/build_corrupted_decks.py
    python scripts/check_formats.py

Inputs:
    data/raw/corrupted_decks_spec.json   swaps chosen by R4 (see docs/corrupted_decks_plan.md)
    data/decks.json                      original meta decks (scripts/build_decks.py)
    data/cards.json                      card database (scripts/build_cards.py)

Output:
    data/corrupted_decks.json            C001..C010, format docs/FORMATS.md + schemas/deck.schema.json

Spec entry (one corrupted deck):
    {
      "deck_id": "C001",
      "original_deck_id": "D001",
      "swaps": [
        {"remove": "<card in the original deck>", "remove_count": 2,
         "add": "<Standard-legal card of the same class or neutral>", "add_count": 2,
         "category": "curve_breaker | no_synergy | weak",
         "reason": "why this makes the deck worse"}
      ]
    }

For every entry the script:
  1. applies the swaps to a copy of the original deck's card counts,
  2. checks the deckbuilding rules (30 cards, copy limits, class legality, Standard only,
     2-3 copies changed per deck, no sideboard/Fabled-companion originals),
  3. re-encodes the deck code (hearthstone.deckstrings) and checks the round trip,
  4. writes a deck object with a `corruption` block: original_deck_id, removed, inserted,
     rationale (built from the swap reasons, so it always matches the spec).

`name`, `hero_class`, `stats`, `patch` and the matchup fields are copied from the original deck, so nothing
that reaches the LLM prompt reveals the corruption (see docs/FORMATS.md).
The output is deterministic: same inputs -> same bytes.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from hearthstone.deckstrings import FormatType, parse_deckstring, write_deckstring

ROOT = Path(__file__).resolve().parent.parent
DECKS_PATH = ROOT / "data/decks.json"
CARDS_PATH = ROOT / "data/cards.json"
SPEC_PATH = ROOT / "data/raw/corrupted_decks_spec.json"
OUT_PATH = ROOT / "data/corrupted_decks.json"

CATEGORIES = {"curve_breaker", "no_synergy", "weak"}
MIN_CHANGED, MAX_CHANGED = 2, 3      # copies swapped per corrupted deck
MAX_COPIES = 2
MAX_LEGENDARY = 1
DECK_ID_RE = re.compile(r"^C[0-9]{3}$")
ORIGINAL_ID_RE = re.compile(r"^D[0-9]{3}$")


def max_copies(card: dict) -> int:
    return MAX_LEGENDARY if card.get("rarity") == "LEGENDARY" else MAX_COPIES


def card_allowed_for_class(card: dict, hero_class: str) -> bool:
    allowed = set(card.get("classes") or [])
    if card.get("cardClass"):
        allowed.add(card["cardClass"])
    return hero_class in allowed or "NEUTRAL" in allowed


def sort_key(card: dict) -> tuple:
    return (card.get("cost", 99), card["name"])


def build(spec: list, decks: dict, card_list: list) -> tuple[list, list[str]]:
    """Return (corrupted deck objects, error messages). Pure function of its inputs."""
    by_dbf = {c["dbfId"]: c for c in card_list}

    std_by_name: dict[str, dict] = {}
    any_by_name: dict[str, list] = defaultdict(list)
    for c in card_list:
        any_by_name[c["name"]].append(c)
        if c.get("is_standard"):
            if c["name"] in std_by_name:
                # data/cards.json should have one Standard record per name
                std_by_name[c["name"]] = None  # mark ambiguous
            else:
                std_by_name[c["name"]] = c

    errors: list[str] = []
    out: list = []
    seen_ids: set = set()
    used_originals: dict[str, str] = {}

    for idx, entry in enumerate(spec):
        if not isinstance(entry, dict):
            errors.append(f"spec[{idx}]: not an object")
            continue
        cid = entry.get("deck_id")
        did = entry.get("original_deck_id")
        if not isinstance(cid, str) or not DECK_ID_RE.match(cid):
            errors.append(f"spec[{idx}]: bad deck_id {cid!r} (expected C001..C010)")
            continue
        if cid in seen_ids:
            errors.append(f"{cid}: duplicate deck_id in spec")
            continue
        seen_ids.add(cid)
        tag = f"{cid} (from {did})"

        if not isinstance(did, str) or not ORIGINAL_ID_RE.match(did):
            errors.append(f"{tag}: bad original_deck_id {did!r}")
            continue
        orig = decks.get(did)
        if orig is None:
            errors.append(f"{tag}: original deck {did} not found in data/decks.json")
            continue
        if did in used_originals:
            errors.append(f"{tag}: original deck {did} already used by {used_originals[did]}")
            continue
        used_originals[did] = cid
        if orig.get("corruption") is not None:
            errors.append(f"{tag}: original deck {did} is itself corrupted")
            continue

        # The original must be a plain 30-card deck: no sideboard, no Fabled companion cards.
        try:
            o_cards, o_heroes, o_fmt, o_side = parse_deckstring(orig["deck_code"])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{tag}: cannot decode original deck code ({exc})")
            continue
        if o_side:
            errors.append(f"{tag}: original {did} has a sideboard; choose a deck without sideboard")
            continue
        if int(o_fmt) != int(FormatType.FT_STANDARD):
            errors.append(f"{tag}: original {did} is not a Standard deck code")
            continue

        orig_counts: dict[int, int] = {}
        dbf_by_name: dict[str, int] = {}
        missing_card = False
        for c in orig["cards"]:
            orig_counts[c["dbf_id"]] = c["count"]
            dbf_by_name[c["name"]] = c["dbf_id"]
            if c["dbf_id"] not in by_dbf:
                errors.append(
                    f"{tag}: original contains dbfId {c['dbf_id']} ('{c['name']}') not in data/cards.json "
                    f"(Fabled companion?); choose a plain deck"
                )
                missing_card = True
        if missing_card:
            continue
        if dict(o_cards) != orig_counts:
            errors.append(f"{tag}: data/decks.json cards do not match the original deck code")
            continue

        swaps = entry.get("swaps")
        if not isinstance(swaps, list) or not swaps:
            errors.append(f"{tag}: missing 'swaps' list")
            continue

        counts = dict(orig_counts)
        removed_agg: dict[int, int] = defaultdict(int)
        inserted_agg: dict[int, int] = defaultdict(int)
        changed = 0
        deck_ok = True

        for j, sw in enumerate(swaps, start=1):
            st = f"{tag} swap {j}"
            if not isinstance(sw, dict):
                errors.append(f"{st}: not an object")
                deck_ok = False
                continue
            rem, add = sw.get("remove"), sw.get("add")
            rc, ac = sw.get("remove_count"), sw.get("add_count")
            cat, reason = sw.get("category"), sw.get("reason")
            if not isinstance(rem, str) or not isinstance(add, str):
                errors.append(f"{st}: 'remove' and 'add' must be card names")
                deck_ok = False
                continue
            if not isinstance(rc, int) or not isinstance(ac, int) or rc < 1 or ac < 1:
                errors.append(f"{st}: remove_count/add_count must be positive integers")
                deck_ok = False
                continue
            if rc != ac:
                errors.append(f"{st}: remove_count ({rc}) != add_count ({ac}); 30 cards must be preserved")
                deck_ok = False
                continue
            if cat not in CATEGORIES:
                errors.append(f"{st}: category {cat!r} not one of {sorted(CATEGORIES)}")
                deck_ok = False
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f"{st}: missing 'reason'")
                deck_ok = False

            dbf_rem = dbf_by_name.get(rem)
            if dbf_rem is None:
                errors.append(f"{st}: remove card '{rem}' is not in the original deck {did}")
                deck_ok = False
                continue
            if counts.get(dbf_rem, 0) < rc:
                errors.append(f"{st}: cannot remove {rc}x '{rem}' (only {counts.get(dbf_rem, 0)} left)")
                deck_ok = False
                continue

            add_card = std_by_name.get(add)
            if add_card is None:
                others = any_by_name.get(add, [])
                if others:
                    sets = ", ".join(sorted({o.get("set", "?") for o in others}))
                    errors.append(f"{st}: add card '{add}' has no Standard version (sets: {sets})")
                else:
                    errors.append(f"{st}: add card '{add}' not found in data/cards.json")
                deck_ok = False
                continue
            if not card_allowed_for_class(add_card, orig["hero_class"]):
                errors.append(
                    f"{st}: add card '{add}' ({add_card.get('cardClass')}) is not "
                    f"{orig['hero_class']} or NEUTRAL"
                )
                deck_ok = False
                continue
            if add_card.get("type") == "HERO":
                errors.append(f"{st}: add card '{add}' is a HERO card")
                deck_ok = False
                continue
            if "Fabled" in (add_card.get("text") or ""):
                errors.append(f"{st}: add card '{add}' is Fabled (adds companion cards / changes deck size)")
                deck_ok = False
                continue

            new_count = counts.get(add_card["dbfId"], 0) + ac
            if new_count > max_copies(add_card):
                errors.append(
                    f"{st}: adding {ac}x '{add}' gives {new_count} copies "
                    f"(max {max_copies(add_card)})"
                )
                deck_ok = False
                continue

            counts[dbf_rem] = counts.get(dbf_rem, 0) - rc
            counts[add_card["dbfId"]] = new_count
            removed_agg[dbf_rem] += rc
            inserted_agg[add_card["dbfId"]] += ac
            changed += rc

        if not deck_ok:
            continue
        if not (MIN_CHANGED <= changed <= MAX_CHANGED):
            errors.append(f"{tag}: {changed} copies changed; expected {MIN_CHANGED}-{MAX_CHANGED}")
            continue
        counts = {dbf: n for dbf, n in counts.items() if n > 0}
        if sum(counts.values()) != 30:
            errors.append(f"{tag}: final deck has {sum(counts.values())} cards, expected 30")
            continue
        for dbf, n in counts.items():
            c = by_dbf[dbf]
            if not c.get("is_standard"):
                errors.append(f"{tag}: final deck contains non-Standard card '{c['name']}'")
                deck_ok = False
            if not card_allowed_for_class(c, orig["hero_class"]):
                errors.append(f"{tag}: final deck contains '{c['name']}' not allowed for {orig['hero_class']}")
                deck_ok = False
            if n > max_copies(c):
                errors.append(f"{tag}: '{c['name']}' has {n} copies (max {max_copies(c)})")
                deck_ok = False
        for dbf, n in removed_agg.items():
            if n > max_copies(by_dbf[dbf]):
                errors.append(f"{tag}: removed '{by_dbf[dbf]['name']}' count {n} exceeds schema limit 2")
                deck_ok = False
        for dbf, n in inserted_agg.items():
            if n > max_copies(by_dbf[dbf]):
                errors.append(f"{tag}: inserted '{by_dbf[dbf]['name']}' count {n} exceeds schema limit 2")
                deck_ok = False
        if not deck_ok:
            continue

        card_pairs = sorted(counts.items(), key=lambda kv: sort_key(by_dbf[kv[0]]))
        try:
            new_code = write_deckstring(
                [(dbf, n) for dbf, n in card_pairs], o_heroes, FormatType.FT_STANDARD
            )
            rt_cards, rt_heroes, rt_fmt, rt_side = parse_deckstring(new_code)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{tag}: cannot encode deck code ({exc})")
            continue
        if dict(rt_cards) != counts or rt_side or rt_heroes != o_heroes or int(rt_fmt) != 2:
            errors.append(f"{tag}: new deck code does not round-trip")
            continue

        removed = [
            {"dbf_id": dbf, "name": by_dbf[dbf]["name"], "count": n}
            for dbf, n in sorted(removed_agg.items(), key=lambda kv: sort_key(by_dbf[kv[0]]))
        ]
        inserted = [
            {"dbf_id": dbf, "name": by_dbf[dbf]["name"], "count": n}
            for dbf, n in sorted(inserted_agg.items(), key=lambda kv: sort_key(by_dbf[kv[0]]))
        ]
        rationale = " ".join(f"[{sw['category']}] {sw['reason'].strip()}" for sw in swaps)

        out.append({
            "deck_id": cid,
            "deck_code": new_code,
            "name": orig["name"],
            "hero_class": orig["hero_class"],
            "format": orig["format"],
            "cards": [
                {"dbf_id": dbf, "name": by_dbf[dbf]["name"], "count": n}
                for dbf, n in card_pairs
            ],
            "stats": orig["stats"],
            "patch": orig["patch"],
            **{k: orig[k] for k in ("worst_matchups", "matchup_source") if k in orig},
            "corruption": {
                "original_deck_id": did,
                "removed": removed,
                "inserted": inserted,
                "rationale": rationale,
            },
        })

    return out, errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build data/corrupted_decks.json from the corruption spec.")
    parser.add_argument("--spec", type=Path, default=SPEC_PATH)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args(argv)

    card_list = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    decks = {d["deck_id"]: d for d in json.loads(DECKS_PATH.read_text(encoding="utf-8"))}
    spec = json.loads(args.spec.read_text(encoding="utf-8"))

    corrupted, errors = build(spec, decks, card_list)

    print(f"Spec entries: {len(spec)}")
    for d in corrupted:
        corr = d["corruption"]
        print(
            f"  {d['deck_id']} <- {corr['original_deck_id']} {d['name']}: "
            f"{sum(c['count'] for c in corr['removed'])} copies changed "
            f"({sum(c['count'] for c in corr['inserted'])} inserted)"
        )

    if errors:
        print(f"{len(errors)} error(s):")
        for e in errors:
            print("  -", e)
        print("data/corrupted_decks.json was NOT written.")
        return 1

    # Validate the result against the shared deck schema before writing (if jsonschema is installed).
    try:
        from jsonschema import Draft202012Validator, FormatChecker

        schema = json.loads((ROOT / "schemas/deck.schema.json").read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        schema_errors = list(validator.iter_errors(corrupted))
        if schema_errors:
            for err in schema_errors[:20]:
                loc = "/".join(str(p) for p in err.absolute_path)
                print(f"  SCHEMA ERROR [{loc}]: {err.message}")
            print("data/corrupted_decks.json was NOT written.")
            return 1
    except ImportError:
        print("  (jsonschema not installed: skipping schema check; run scripts/check_formats.py)")

    args.out.write_text(json.dumps(corrupted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        shown = args.out.relative_to(ROOT)
    except ValueError:
        shown = args.out
    print(f"Wrote {len(corrupted)} corrupted decks to {shown}. Next: python scripts/check_formats.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
