"""Worst matchups per deck, used by scripts/build_decks.py (docs/data_sources.md, section 10).

Inputs: data/raw/vs_matchups_2026-12-24.csv   archetype vs archetype win rates (vS Data Reaper #365)
        data/raw/matchup_archetypes.csv       our deck name -> vS archetype (empty = no equivalent)
"""
import csv
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data/raw"
MATCHUPS_PATH = RAW / "vs_matchups_2026-12-24.csv"
ARCHETYPES_PATH = RAW / "matchup_archetypes.csv"

MIN_GAMES = 200      # below this the standard error is above ~3.5 percentage points
MAX_MATCHUPS = 3
SOURCE = {
    "source": "vicioussyndicate",
    "report": "Data Reaper #365",
    "rank": "Diamond 4-Legend",
    "period": "2026-12-15/2026-12-22",
    "build": 260747,
    "collected_at": "2026-12-29",
}


def display_name(archetype: str) -> str:
    return archetype.replace("DeathKnight", "Death Knight").replace("DemonHunter", "Demon Hunter")


def worst_matchups(rows: list[dict], archetype: str) -> list[dict]:
    """The lowest win rates of one archetype: unfavorable (< 50%), no mirror, enough games."""
    found = [
        {"opponent": display_name(r["opponent"]), "winrate": float(r["winrate"]), "games": int(r["games"])}
        for r in rows
        if r["deck"] == archetype and r["opponent"] != archetype
        and int(r["games"]) >= MIN_GAMES and float(r["winrate"]) < 0.5
    ]
    return sorted(found, key=lambda m: (m["winrate"], m["opponent"]))[:MAX_MATCHUPS]


def load() -> dict[str, dict]:
    """Deck name -> the two optional deck fields; {} for a deck without a vS equivalent."""
    with MATCHUPS_PATH.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(line for line in f if not line.startswith("#")))
    known = {r["deck"] for r in rows}
    out = {}
    with ARCHETYPES_PATH.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            arch = r["vs_archetype"].strip()
            if not arch:
                out[r["name"]] = {}
                continue
            if arch not in known:
                raise ValueError(f"{r['name']}: unknown vS archetype '{arch}'")
            out[r["name"]] = {
                "worst_matchups": worst_matchups(rows, arch),
                "matchup_source": {"archetype": display_name(arch), **SOURCE},
            }
    return out
