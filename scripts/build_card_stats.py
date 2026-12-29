"""Build data/card_stats.json from the HSMonk mulligan tables.

Usage: python scripts/build_card_stats.py

Input : data/raw/hsmonk_mulligan_2026-12-15.txt  (copied from hsmonk.com, see the header of that file)
        data/decks.json                          (built by scripts/build_decks.py)
        data/raw/cards.json                      (all cards, to turn card ids into dbfIds)
        data/raw/hsmonk_lists_2026-12-29.csv     (deck lists, for the inclusion rates; see scripts/build_meta_variants.py)
Output: data/card_stats.json                     (format: docs/FORMATS.md)

Where the numbers come from:
  Every deck in data/decks.json has an HSMonk archetype page, e.g. "C'Thun Druid" ->
  https://hsmonk.com/meta/cthun-druid?period=past-3 (Standard, Diamond-Legend, last 3 days).
  Its "Mulligan guide" table gives, for each card of that archetype:
    wr_drawn    win rate of games in which the card was drawn            (main RQ2 metric)
    wr_in_hand  win rate of games with the card in hand after the mulligan
    n_in_hand   number of those games
    kept        how often the card is kept in the mulligan
  HSMonk shows whole percentages only, so all rates have 2 decimals (0.58).

Output layout:
  "decks": one entry per deck: the archetype page, its winrate and games.
  "cards": one entry per card that appears in any table:
      "by_deck": stats of the card inside that deck's archetype (use for cards the LLM removes)
      "overall": the same stats pooled over all archetypes, weighted by n_in_hand
                 (use for cards the LLM adds, when the card has no by_deck entry for that deck)
      "inclusion": how many meta lists play the card, "by_deck" (lists of that deck's archetype)
                   and "by_class" (all lists of the class). No entry = 0 of those lists play it.
  A value with n_in_hand < MIN_SAMPLE is kept but marked "low_sample": true.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_meta_variants as meta  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/hsmonk_mulligan_2026-12-15.txt"
DECKS = ROOT / "data/decks.json"
ALL_CARDS = ROOT / "data/raw/cards.json"
OUT = ROOT / "data/card_stats.json"

MIN_SAMPLE = 100  # HSMonk gives no mulligan advice below 100 games either
META = {
    "source": "other",
    "site": "HSMonk (Firestone tracker data)",
    "url_pattern": "https://hsmonk.com/meta/<archetype>?period=past-3",
    "format": "STANDARD",
    "rank": "Diamond-Legend",
    "period": "last 3 days (12-15 Dec 2026)",
    "patch": "37.2.2",
    "collected_at": "2026-12-15",
    "min_sample": MIN_SAMPLE,
}


def slug(name: str) -> str:
    """HSMonk page name for a deck name: "C'Thun Druid" -> "cthun-druid"."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def rate(value: str):
    return round(int(value) / 100, 2) if value else None


def read_tables(path: Path) -> dict:
    tables, current = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("# "):
            continue
        if line == "#":
            current = None
        elif "|" in line:
            name, wr, games, ref = line.split("|")
            current = tables[name] = {"winrate": rate(wr), "games": int(games),
                                      "reference_wr_in_hand": rate(ref), "rows": []}
        else:
            card_id, advice, wr_hand, n_hand, kept, wr_drawn = line.split(",")
            n = int(n_hand) if n_hand else 0
            current["rows"].append({
                "card_id": card_id,
                "wr_drawn": rate(wr_drawn),
                "wr_in_hand": rate(wr_hand) if n else None,
                "n_in_hand": n,
                "kept": rate(kept),
                "mulligan_advice": advice or None,
            })
    return tables


def pooled(entries: list) -> dict:
    """Mean of each rate over archetypes, weighted by n_in_hand (rounded to 3 decimals)."""
    out = {"n_in_hand": sum(e["n_in_hand"] for e in entries), "n_decks": len(entries)}
    for key in ("wr_drawn", "wr_in_hand"):
        pairs = [(e[key], e["n_in_hand"]) for e in entries if e[key] is not None and e["n_in_hand"]]
        weight = sum(w for _, w in pairs)
        out[key] = round(sum(v * w for v, w in pairs) / weight, 3) if weight else None
    out["low_sample"] = out["n_in_hand"] < MIN_SAMPLE
    return out


def main() -> None:
    tables = read_tables(RAW)
    decks = json.loads(DECKS.read_text(encoding="utf-8"))
    all_cards = json.loads(ALL_CARDS.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in all_cards}
    by_dbf = {c["dbfId"]: c for c in all_cards}

    archetypes = meta.variants(decks, all_cards)
    # HSMonk sometimes shows another print of the same card (TTN_843 vs CORE_TTN_843):
    # use the print that is in the deck lists.
    list_print = {by_dbf[dbf]["name"]: by_dbf[dbf]
                  for a in archetypes.values() for v in a["variants"] for dbf in v["cards"]}

    deck_info, cards, problems = {}, {}, []
    for deck in decks:
        page = slug(deck["name"])
        table = tables.get(page)
        if table is None:
            problems.append(f"{deck['deck_id']} {deck['name']}: no HSMonk table '{page}'")
            continue
        deck_info[deck["deck_id"]] = {
            "name": deck["name"], "archetype_page": page, "winrate": table["winrate"],
            "games": table["games"], "reference_wr_in_hand": table["reference_wr_in_hand"]}
        in_deck = {c["dbf_id"] for c in deck["cards"]}
        seen = set()
        for row in table["rows"]:
            card = by_id.get(row["card_id"])
            if card is None:
                problems.append(f"{page}: unknown card id {row['card_id']}")
                continue
            card = list_print.get(card["name"], card)
            entry = cards.setdefault(card["dbfId"], {
                "dbf_id": card["dbfId"], "card_id": card["id"], "name": card["name"],
                "card_class": card.get("cardClass", "NONE"),
                "collectible": bool(card.get("collectible")), "by_deck": {}})
            stats = {k: v for k, v in row.items() if k != "card_id"}
            stats["in_deck_list"] = card["dbfId"] in in_deck
            stats["low_sample"] = row["n_in_hand"] < MIN_SAMPLE
            entry["by_deck"][deck["deck_id"]] = stats
            seen.add(card["dbfId"])
        missing = [c["name"] for c in deck["cards"] if c["dbf_id"] not in seen]
        deck_info[deck["deck_id"]]["cards_with_stats"] = f"{len(in_deck & seen)}/{len(in_deck)}"
        if missing:
            deck_info[deck["deck_id"]]["cards_without_stats"] = missing

    # Inclusion rates (docs/data_sources.md, section 11). A card that is in a meta list but in
    # no mulligan table gets an entry without win rates (overall.wr_drawn = null).
    by_class = {}
    groups = [("by_deck", i, a["variants"]) for a in archetypes.values() for i in a["deck_ids"]]
    for a in archetypes.values():
        by_class.setdefault(a["hero_class"], []).extend(a["variants"])
    groups += [("by_class", c, lists) for c, lists in sorted(by_class.items())]
    for entry in cards.values():
        entry["inclusion"] = {"by_deck": {}, "by_class": {}}
    for kind, key, lists in groups:
        for dbf, rates in meta.inclusion(lists).items():
            card = by_dbf[dbf]
            entry = cards.setdefault(dbf, {
                "dbf_id": dbf, "card_id": card["id"], "name": card["name"],
                "card_class": card.get("cardClass", "NONE"),
                "collectible": bool(card.get("collectible")), "by_deck": {},
                "inclusion": {"by_deck": {}, "by_class": {}}})
            entry["inclusion"][kind][key] = rates
        if kind == "by_deck":
            deck_info[key]["inclusion_lists"] = len(lists)
            deck_info[key]["inclusion_few_lists"] = len(lists) < meta.MIN_LISTS

    for entry in cards.values():
        entry["inclusion"]["by_deck"] = dict(sorted(entry["inclusion"]["by_deck"].items()))
        entry["overall"] = pooled(list(entry["by_deck"].values()))

    if problems:
        raise SystemExit("ERRORS:\n  " + "\n  ".join(problems))

    out = {**META,
           "inclusion": {"collected_at": meta.META["collected_at"], "period": meta.META["period"],
                         "min_games": meta.MIN_GAMES, "min_lists": meta.MIN_LISTS,
                         "class_lists": {c: len(v) for c, v in sorted(by_class.items())}},
           "decks": deck_info,
           "cards": sorted(cards.values(), key=lambda e: e["dbf_id"])}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    total = sum(len({c["dbf_id"] for c in deck["cards"]}) for deck in decks)
    have = sum(int(d["cards_with_stats"].split("/")[0]) for d in deck_info.values())
    print(f"Wrote {len(cards)} cards for {len(deck_info)} decks to {OUT.relative_to(ROOT)}")
    print(f"Deck cards with stats: {have}/{total}")
    for deck_id, d in deck_info.items():
        if "cards_without_stats" in d:
            print(f"  {deck_id} {d['name']}: no stats for {', '.join(d['cards_without_stats'])}")


if __name__ == "__main__":
    main()
