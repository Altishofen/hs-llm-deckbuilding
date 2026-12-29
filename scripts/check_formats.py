"""Check all data and result files against the shared schemas.

Usage: python scripts/check_formats.py
Exit code 0 = everything OK, 1 = at least one problem.
"""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parent.parent
DECK_SCHEMA = json.loads((ROOT / "schemas/deck.schema.json").read_text(encoding="utf-8"))
SUGG_SCHEMA = json.loads((ROOT / "schemas/suggestion.schema.json").read_text(encoding="utf-8"))

deck_validator = Draft202012Validator(DECK_SCHEMA, format_checker=FormatChecker())
sugg_validator = Draft202012Validator(SUGG_SCHEMA, format_checker=FormatChecker())


def check_decks(path: Path) -> list[str]:
    problems = []
    data = json.loads(path.read_text(encoding="utf-8"))
    for err in deck_validator.iter_errors(data):
        loc = "/".join(str(p) for p in err.absolute_path)
        problems.append(f"{path.name} [{loc}]: {err.message}")
    if not isinstance(data, list):
        return problems
    seen_ids = set()
    for deck in data:
        did = deck.get("deck_id", "?")
        if did in seen_ids:
            problems.append(f"{path.name} [{did}]: duplicate deck_id")
        seen_ids.add(did)
        total = sum(c.get("count", 0) for c in deck.get("cards", []))
        if total != 30:
            problems.append(f"{path.name} [{did}]: deck has {total} cards, expected 30")
        dbf = [c.get("dbf_id") for c in deck.get("cards", [])]
        if len(dbf) != len(set(dbf)):
            problems.append(f"{path.name} [{did}]: same dbf_id listed twice (merge into count=2)")
    return problems


def check_suggestion(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        f"{path.relative_to(ROOT)} [{'/'.join(str(p) for p in e.absolute_path)}]: {e.message}"
        for e in sugg_validator.iter_errors(data)
    ]


def main() -> int:
    problems = []
    deck_files = [ROOT / "data/decks.json", ROOT / "data/corrupted_decks.json",
                  ROOT / "data/random_decks.json", ROOT / "data/examples/decks_example.json"]
    for f in deck_files:
        if f.exists():
            problems += check_decks(f)
    sugg_files = [ROOT / "data/examples/suggestion_example.json"]
    sugg_files += [p for p in (ROOT / "results").rglob("*.json")]
    for f in sugg_files:
        problems += check_suggestion(f)

    if problems:
        print(f"{len(problems)} problem(s):")
        for p in problems:
            print("  -", p)
        return 1
    print("All files match the shared formats.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
