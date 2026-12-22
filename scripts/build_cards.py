"""Build data/cards.json from the raw HearthstoneJSON dump.

Usage: python scripts/build_cards.py

Input : data/raw/cards.collectible.json  (HearthstoneJSON, enUS, build 260263)
Output: data/cards.json

What it does (see docs/FORMATS.md, section 3):
  1. Keeps only the fields listed in FORMATS.md.
  2. Cleans card text: removes HTML tags, [x], the $ and # markers,
     dynamic in-game parts and {0}-style placeholders; joins lines.
  3. Adds is_standard (True if the card's set is in STANDARD_SETS).
  4. Drops hero skins (set HERO_SKINS): they are cosmetic, not deck cards.

Only the Python standard library is used. The raw file is never modified,
and nothing is downloaded, so the output is fully reproducible.
"""
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/cards.collectible.json"
OUT = ROOT / "data/cards.json"

# SHA-256 of the raw file we froze for this project (see data/raw/README.md).
EXPECTED_SHA256 = "e2cbc756b49ba3b153699b2b26336f55f588efc03bdac6e788ad12bb22fcfe67"

# Standard sets for patch 37.2.2 (Year of the Scarab, December 2026).
# Source: https://hearthstone.wiki.gg/wiki/Standard_format
STANDARD_SETS = {
    "CORE",                    # Core set
    "EVENT",                   # Event set
    "EMERALD_DREAM",           # Into the Emerald Dream (Mar 2025)
    "THE_LOST_CITY",           # The Lost City of Un'Goro (Jul 2025)
    "TIME_TRAVEL",             # Across the Timeways (Nov 2025)
    "CATACLYSM",               # Cataclysm (Mar 2026)
    "ESCAPEFROM_VIOLET_HOLD",  # Escape from Violet Hold (Jul 2026)
    "BE",                      # Reign of the Black Empire (Oct 2026)
}

EXCLUDED_SETS = {"HERO_SKINS"}

FIELDS = ["dbfId", "id", "name", "cardClass", "classes", "cost", "attack",
          "health", "type", "rarity", "set", "text", "mechanics"]


def clean_text(raw: str) -> str:
    """Turn HearthstoneJSON card text into plain readable text."""
    if not raw:
        return ""
    t = raw.split("@")[0]                     # text after '@' is in-game only
    t = t.replace("[x]", "")                  # layout marker
    t = re.sub(r"</?[a-zA-Z][^>]*>", "", t)   # <b>, </b>, <i>, </I> ...
    t = re.sub(r"[$#](\d+)", r"\1", t)        # $3 / #4 -> 3 / 4 (spell damage / healing markers)
    t = re.sub(r"\{\d+\}", "", t)             # {0}, {1}: values filled in only in game
    t = t.replace(" ", " ").replace("\n", " ")
    t = re.sub(r"\(\s*\)", "", t)              # empty brackets left by placeholders
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([.,:;!?)])", r"\1", t)   # "Herald ." -> "Herald."
    t = re.sub(r"^[,\s]+|(?<=\s),\s*", "", t) # stray commas left by placeholders
    return re.sub(r"\s+", " ", t).strip()


def build_card(raw: dict) -> dict:
    card = {}
    for f in FIELDS:
        if f == "text":
            card["text"] = clean_text(raw.get("collectionText") or raw.get("text", ""))
        elif f in raw:
            card[f] = raw[f]
    card["is_standard"] = raw.get("set") in STANDARD_SETS
    return card


def main() -> int:
    data = RAW.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != EXPECTED_SHA256:
        print(f"WARNING: raw file hash {sha} does not match the frozen file "
              f"({EXPECTED_SHA256}). Results may differ from the report.")

    raw_cards = json.loads(data)
    cards = [build_card(c) for c in raw_cards if c.get("set") not in EXCLUDED_SETS]
    cards.sort(key=lambda c: c["dbfId"])

    # Sanity checks
    ids = [c["dbfId"] for c in cards]
    assert len(ids) == len(set(ids)), "duplicate dbfId"
    leftovers = [c["name"] for c in cards if re.search(r"[<>{}$#\[\]]", c["text"])]
    unknown_std = STANDARD_SETS - {c["set"] for c in cards}
    if unknown_std:
        print(f"WARNING: Standard sets not found in raw file: {sorted(unknown_std)}")

    OUT.write_text(json.dumps(cards, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    std = [c for c in cards if c["is_standard"]]
    print(f"Raw cards: {len(raw_cards)}  ->  written: {len(cards)} "
          f"(dropped {len(raw_cards) - len(cards)} hero skins)")
    print(f"Standard: {len(std)}  Wild only: {len(cards) - len(std)}")
    print("Standard cards per set:", dict(Counter(c['set'] for c in std).most_common()))
    print("Standard cards per class:", dict(Counter(c.get('cardClass', 'NONE') for c in std).most_common()))
    if leftovers:
        print(f"WARNING: {len(leftovers)} card texts still contain markup, e.g. {leftovers[:5]}")
    print(f"Output: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
