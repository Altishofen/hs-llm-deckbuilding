"""Build data/meta_variants.json: the meta variants of every archetype.

Usage: python scripts/build_meta_variants.py

Input : data/raw/hsmonk_lists_2026-12-29.csv  (deck lists copied from hsmonk.com/decks, docs/data_sources.md section 11)
        data/decks.json                       (built by scripts/build_decks.py)
        data/raw/cards.json                   (all cards, to turn dbfIds into names)
Output: data/meta_variants.json               (format: docs/FORMATS.md, section 5)

scripts/build_card_stats.py uses variants() and inclusion() from this file to add the
inclusion rates to data/card_stats.json.

Rules:
  - Only lists of exactly 30 cards (drops XL Rafaamlock, 40, and Thief Priest, 20).
  - Only lists with at least MIN_GAMES games in one of the collected windows.
  - Our own 24 decks are part of the pool too. If HSMonk still shows the same list it is
    counted once ("same_as" holds our deck ID).
  - "games" and "winrate" come from Diamond-Legend, since the last patch, when the list is in
    that table; otherwise from the collected window with the most games ("window").
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

from hearthstone.deckstrings import parse_deckstring

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/hsmonk_lists_2026-12-29.csv"
DECKS = ROOT / "data/decks.json"
ALL_CARDS = ROOT / "data/raw/cards.json"
OUT = ROOT / "data/meta_variants.json"

MIN_GAMES = 100
MIN_LISTS = 5  # archetypes with fewer lists are marked "few_lists"
MAIN_WINDOW = ("last-patch", "diamond-legend")
# HSMonk now files our Godfrey Warlock list (D024) under Impfernal Warlock.
RENAMED = {"godfrey-warlock": "impfernal-warlock"}
META = {
    "source": "other",
    "site": "HSMonk (Firestone tracker data)",
    "url_pattern": "https://hsmonk.com/decks/<list_id>",
    "format": "STANDARD",
    "rank": "Diamond-Legend",
    "period": "since the last patch (10-29 Dec 2026)",
    "patch": "37.2.2",
    "collected_at": "2026-12-29",
    "min_games": MIN_GAMES,
    "min_lists": MIN_LISTS,
}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def slug(name: str) -> str:
    """HSMonk page name of a deck: "C'Thun Druid" -> "cthun-druid"."""
    page = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")
    return RENAMED.get(page, page)


def variants(decks: list, all_cards: list) -> dict:
    """archetype -> {"hero_class", "deck_ids", "variants"}; most played list first."""
    by_dbf = {c["dbfId"]: c for c in all_cards}
    # One card can have several prints (TTN_843 / CORE_TTN_843): use the print of our decks.
    print_of = {c["name"]: c["dbf_id"] for d in decks for c in d["cards"]}

    rows = {}
    with RAW.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.setdefault((row["archetype"], row["list_id"]), []).append(row)

    out = {}
    for (archetype, list_id), windows in rows.items():
        code = windows[0]["deck_code"]
        counts, heroes = parse_deckstring(code)[:2]
        if sum(n for _, n in counts) != 30:
            continue
        best = next((w for w in windows if (w["period"], w["rank"]) == MAIN_WINDOW),
                    max(windows, key=lambda w: int(w["games"])))
        if int(best["games"]) < MIN_GAMES:
            continue
        cards = Counter()
        for dbf, n in counts:
            cards[print_of.get(by_dbf[dbf]["name"], dbf)] += n
        entry = out.setdefault(archetype, {"hero_class": by_dbf[heroes[0]]["cardClass"],
                                           "deck_ids": [], "variants": []})
        entry["variants"].append({
            "list_id": list_id, "same_as": None, "deck_code": code,
            "games": int(best["games"]), "winrate": round(float(best["winrate"]) / 100, 4),
            "window": f"{best['period']}, {best['rank']}", "cards": cards})

    for deck in decks:
        entry = out.setdefault(slug(deck["name"]), {"hero_class": deck["hero_class"],
                                                   "deck_ids": [], "variants": []})
        entry["deck_ids"].append(deck["deck_id"])
        cards = Counter({c["dbf_id"]: c["count"] for c in deck["cards"]})
        same = next((v for v in entry["variants"] if v["cards"] == cards), None)
        if same:
            same["same_as"] = deck["deck_id"]
        else:
            entry["variants"].append({
                "list_id": None, "same_as": deck["deck_id"], "deck_code": deck["deck_code"],
                "games": deck["stats"]["games"], "winrate": deck["stats"]["winrate"],
                "window": "decks.json (12-15 Dec, diamond-legend)", "cards": cards})

    for entry in out.values():
        entry["variants"].sort(key=lambda v: (-v["games"], v["deck_code"]))
    return dict(sorted(out.items()))


def inclusion(lists: list) -> dict:
    """dbf_id -> {"rate": share of the lists with the card, "rate_games": the same, weighted by games}."""
    games = sum(v["games"] for v in lists)
    out = {}
    for dbf in {d for v in lists for d in v["cards"]}:
        having = [v for v in lists if dbf in v["cards"]]
        out[dbf] = {"rate": round(len(having) / len(lists), 3),
                    "rate_games": round(sum(v["games"] for v in having) / games, 3)}
    return out


def main() -> None:
    decks, all_cards = load(DECKS), load(ALL_CARDS)
    by_dbf = {c["dbfId"]: c for c in all_cards}
    archetypes = variants(decks, all_cards)

    lines = []
    for name, a in archetypes.items():
        head = {"hero_class": a["hero_class"], "deck_ids": a["deck_ids"],
                "n_lists": len(a["variants"]), "few_lists": len(a["variants"]) < MIN_LISTS}
        items = []
        for v in a["variants"]:
            cards = sorted(v["cards"].items(), key=lambda x: (by_dbf[x[0]].get("cost", 99), x[0]))
            items.append("      " + json.dumps({**v, "cards": [
                {"dbf_id": d, "name": by_dbf[d]["name"], "count": n} for d, n in cards]}, ensure_ascii=False))
        lines.append(f"    {json.dumps(name)}: {json.dumps(head)[:-1]}, \"variants\": [\n" + ",\n".join(items) + "\n    ]}")
    deck_archetypes = {i: n for n, a in archetypes.items() for i in a["deck_ids"]}
    top = {**META, "deck_archetypes": dict(sorted(deck_archetypes.items()))}
    text = json.dumps(top, ensure_ascii=False, indent=2)[:-2] + ',\n  "archetypes": {\n' + ",\n".join(lines) + "\n  }\n}\n"
    json.loads(text)
    OUT.write_text(text, encoding="utf-8")

    print(f"Wrote {sum(len(a['variants']) for a in archetypes.values())} lists of "
          f"{len(archetypes)} archetypes to {OUT.relative_to(ROOT)}")
    for deck in decks:
        a = archetypes[slug(deck["name"])]
        n = len(a["variants"])
        print(f"  {deck['deck_id']} {slug(deck['name'])}: {n} lists, {n - 1} besides the deck itself"
              + (" (FEW)" if n < MIN_LISTS else ""))


if __name__ == "__main__":
    main()
