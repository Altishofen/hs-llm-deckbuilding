"""Build data/decks.json from the selected deck list.

Usage: python scripts/build_decks.py

Input : data/raw/decks_selected.csv   (see docs/data_sources.md, section 6)
        data/cards.json               (built by scripts/build_cards.py)
        data/raw/cards.collectible.json (only to look up hero portraits)
        data/raw/cards.json           (all cards, only to look up Fabled companion cards)
        data/raw/vs_matchups_*.csv, data/raw/matchup_archetypes.csv (worst matchups, see scripts/matchups.py)
Output: data/decks.json               (format: docs/FORMATS.md, schemas/deck.schema.json)

CSV columns (one row per deck, in selection order; deck_id = D001, D002, ...):
  deck_code    deck code (the AAE... string)
  name         deck name as shown on the site, e.g. "C'Thun Druid"
  winrate      percent, e.g. 61.8
  games        number of games, e.g. 717
  source       hsguru / hsreplay / other (HSMonk is "other"; it uses the same Firestone data as HSGuru)
  url          link to the deck or list page the numbers come from
  collected_at date you copied the numbers, YYYY-MM-DD
  notes        free text, optional

Selection rules checked (docs/data_sources.md, section 6):
  ERRORS (no output written):  bad deck code, not 30 cards, card not Standard,
      card of another class, games < 400, collected after 2026-12-21,
      more than 3 decks of one class.
  WARNINGS (output still written): not 20-25 decks, fewer than 8 classes,
      near-duplicate lists of the same class (< 5 cards apart).
"""
import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from hearthstone.deckstrings import parse_deckstring

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_cards import STANDARD_SETS  # noqa: E402
from matchups import load as load_matchups  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data/raw/decks_selected.csv"
CARDS_PATH = ROOT / "data/cards.json"
RAW_PATH = ROOT / "data/raw/cards.collectible.json"
ALL_PATH = ROOT / "data/raw/cards.json"
OUT = ROOT / "data/decks.json"

PATCH = "37.2.2"
SOURCES = {"hsguru", "hsreplay", "other"}
MIN_GAMES = 400
LAST_DAY = date(2026, 12, 21)
MIN_DECKS, MAX_DECKS = 20, 25
MIN_CLASSES = 8
MAX_PER_CLASS = 3
MIN_CARD_DIFF = 5


def card_diff(a: Counter, b: Counter) -> int:
    """Number of card copies in deck a that are not in deck b."""
    return sum((a - b).values())


def main() -> int:
    cards = {c["dbfId"]: c for c in json.loads(CARDS_PATH.read_text(encoding="utf-8"))}
    raw = {c["dbfId"]: c for c in json.loads(RAW_PATH.read_text(encoding="utf-8"))}
    every = {c["dbfId"]: c for c in json.loads(ALL_PATH.read_text(encoding="utf-8"))}
    rows = list(csv.DictReader(CSV_PATH.open(encoding="utf-8")))
    rows = [r for r in rows if (r.get("deck_code") or "").strip()]

    matchups = load_matchups()

    errors, warnings, decks, contents, fabled = [], [], [], {}, []

    for i, row in enumerate(rows, start=1):
        did = f"D{i:03d}"
        tag = f"{did} ({row.get('name', '').strip() or '?'})"
        code = row["deck_code"].strip()
        try:
            dbf_counts, heroes, fmt, *rest = parse_deckstring(code)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{tag}: cannot decode deck code ({exc})")
            continue
        sideboards = rest[0] if rest else []
        if sideboards:
            warnings.append(f"{tag}: deck has a sideboard ({len(sideboards)} cards), ignored; see open points")

        hero = raw.get(heroes[0], {}) if heroes else {}
        hero_class = hero.get("cardClass")
        if hero_class not in {"DEATHKNIGHT", "DEMONHUNTER", "DRUID", "HUNTER", "MAGE", "PALADIN",
                              "PRIEST", "ROGUE", "SHAMAN", "WARLOCK", "WARRIOR"}:
            errors.append(f"{tag}: unknown hero class for hero dbfId {heroes}")
            continue
        if int(fmt) != 2:
            errors.append(f"{tag}: deck code is not Standard (format {int(fmt)})")

        entries, total = [], 0
        for dbf, n in sorted(dbf_counts, key=lambda x: (cards.get(x[0], every.get(x[0], {})).get("cost", 99), x[0])):
            c = cards.get(dbf)
            if c is None:
                # Fabled companions: a Fabled legendary brings 2 extra non-collectible
                # cards into the deck (e.g. TIME_850 -> TIME_850t). They are in the deck
                # code but not in the collectible file. Accept them only if their parent
                # card is in the same deck.
                comp = every.get(dbf)
                deck_ids = {cards[d]["id"] for d, _ in dbf_counts if d in cards}
                parent = comp and next((p for p in deck_ids if comp["id"].startswith(p + "t")), None)
                if not parent:
                    errors.append(f"{tag}: dbfId {dbf} not in data/cards.json")
                    continue
                c = {"name": comp["name"], "is_standard": comp.get("set") in STANDARD_SETS,
                     "set": comp.get("set"), "cardClass": comp.get("cardClass"),
                     "classes": comp.get("classes"), "cost": comp.get("cost", 99)}
                fabled.append(f"{tag}: '{comp['name']}' (companion of {parent})")
            if not c["is_standard"]:
                errors.append(f"{tag}: '{c['name']}' is not Standard ({c['set']})")
            allowed = set(c.get("classes") or [c.get("cardClass")])
            if hero_class not in allowed and "NEUTRAL" not in allowed:
                errors.append(f"{tag}: '{c['name']}' is not a {hero_class} card")
            entries.append({"dbf_id": dbf, "name": c["name"], "count": n})
            total += n
        if total != 30:
            errors.append(f"{tag}: {total} cards, expected 30")

        try:
            winrate = round(float(row["winrate"].strip().rstrip("%")) / 100, 4)
            games = int(row["games"].replace(",", "").replace(".", "").strip())
            collected = date.fromisoformat(row["collected_at"].strip())
        except (ValueError, KeyError) as exc:
            errors.append(f"{tag}: bad winrate/games/collected_at ({exc})")
            continue
        if games < MIN_GAMES:
            errors.append(f"{tag}: only {games} games (minimum {MIN_GAMES})")
        if collected > LAST_DAY:
            errors.append(f"{tag}: collected {collected}, after the last day {LAST_DAY}")

        source = (row.get("source") or "hsguru").strip().lower()
        if source not in SOURCES:
            errors.append(f"{tag}: source '{source}' not one of {sorted(SOURCES)}")


        for other_id, (other_class, other_cards) in contents.items():
            if other_class == hero_class:
                d = card_diff(Counter(dict(dbf_counts)), other_cards)
                if d < MIN_CARD_DIFF:
                    warnings.append(f"{tag}: only {d} cards different from {other_id} (near-duplicate)")
        contents[did] = (hero_class, Counter(dict(dbf_counts)))

        name = row["name"].strip()
        if name not in matchups:
            errors.append(f"{tag}: not listed in data/raw/matchup_archetypes.csv")
            continue
        if not matchups[name]:
            warnings.append(f"{tag}: no matchup data (no equivalent vS archetype)")

        decks.append({
            "deck_id": did,
            "deck_code": code,
            "name": name,
            "hero_class": hero_class,
            "format": "STANDARD",
            "cards": entries,
            "stats": {"winrate": winrate, "games": games, "source": source,
                      "collected_at": collected.isoformat()},
            "patch": PATCH,
            **matchups[name],
            "corruption": None,
        })

    per_class = Counter(d["hero_class"] for d in decks)
    for cls, n in per_class.items():
        if n > MAX_PER_CLASS:
            errors.append(f"{cls}: {n} decks (maximum {MAX_PER_CLASS})")
    if not MIN_DECKS <= len(rows) <= MAX_DECKS:
        warnings.append(f"{len(rows)} decks in the CSV (target {MIN_DECKS}-{MAX_DECKS})")
    if len(per_class) < MIN_CLASSES:
        warnings.append(f"only {len(per_class)} classes (target at least {MIN_CLASSES})")

    print(f"Decks read: {len(rows)}")
    print("Per class:", dict(per_class.most_common()))
    if fabled:
        print(f"Fabled companion cards accepted ({len(fabled)}):")
        for f in fabled:
            print("   ", f)
    for w in warnings:
        print("  WARNING:", w)
    for e in errors:
        print("  ERROR:", e)
    if errors:
        print(f"{len(errors)} error(s): data/decks.json was NOT written.")
        return 1
    OUT.write_text(json.dumps(decks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(decks)} decks to {OUT.relative_to(ROOT)}. Next: python scripts/check_formats.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
