"""Deck legality validator and change-application engine (Role 2 — Validator & Tools).

Exposes:
  - `validate_deck(deck, ...)`: checks all Hearthstone Standard deck rules.
  - `apply_changes(deck, changes, ...)`: applies up to 3 single-card substitutions,
    validates the resulting deck, and re-encodes `final_deck_code` if legal.

`src/pipeline.py` automatically imports `apply_changes` from `src.validator` and
expects the return dict:
    {
        "is_legal": bool,
        "errors": list[str],
        "hallucinated_cards": list[str],
        "final_deck_code": str | None,
    }
"""
from __future__ import annotations

import difflib
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.deckcodes import HERO_DBF_IDS, encode

ROOT = Path(__file__).resolve().parent.parent
CARDS_PATH = ROOT / "data" / "cards.json"
RAW_COLLECTIBLE_PATH = ROOT / "data" / "raw" / "cards.collectible.json"
RAW_ALL_PATH = ROOT / "data" / "raw" / "cards.json"

TOTAL_DECK_SIZE = 30
MAX_CHANGES = 3
TYPO_SIMILARITY_THRESHOLD = 0.80

STANDARD_SETS = {
    "CORE",
    "EVENT",
    "EMERALD_DREAM",
    "THE_LOST_CITY",
    "TIME_TRAVEL",
    "CATACLYSM",
    "ESCAPEFROM_VIOLET_HOLD",
    "BE",
}

OLD_GOD_NAMES = {
    "C'Thun, Eye of the Empire",
    "N'Zoth, Dream's End",
    "Y'Shaarj, Titan Bane",
    "Mastermind Yogg-Saron",
}


class CardDatabase:
    """Indexed view of collectible cards, companion cards, and extra metadata (runes/spellSchool)."""

    def __init__(
        self,
        cards: list[dict[str, Any]],
        *,
        all_cards: list[dict[str, Any]] | None = None,
        extra_by_dbf: dict[int, dict[str, Any]] | None = None,
    ) -> None:
        self.cards = cards
        self.by_dbf: dict[int, dict[str, Any]] = {}
        self.by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.by_lower: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.extra_by_dbf: dict[int, dict[str, Any]] = extra_by_dbf or {}

        for card in cards:
            dbf = card.get("dbfId") or card.get("dbf_id")
            if dbf is not None:
                self.by_dbf[int(dbf)] = card
            name = card.get("name")
            if isinstance(name, str) and name:
                self.by_name[name].append(card)
                self.by_lower[name.lower()].append(card)

        self.companion_by_dbf: dict[int, dict[str, Any]] = {}
        self.companion_by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if all_cards:
            for card in all_cards:
                dbf = card.get("dbfId") or card.get("dbf_id")
                if dbf is None:
                    continue
                dbf_int = int(dbf)
                if dbf_int not in self.by_dbf:
                    self.companion_by_dbf[dbf_int] = card
                    name = card.get("name")
                    if isinstance(name, str) and name:
                        self.companion_by_name[name].append(card)

        self._all_names = list(self.by_name.keys())

    def card_is_standard(self, card: dict[str, Any]) -> bool:
        if "is_standard" in card:
            return bool(card["is_standard"])
        return card.get("set") in STANDARD_SETS

    def allowed_classes(self, card: dict[str, Any]) -> set[str]:
        allowed = {str(x).upper() for x in (card.get("classes") or []) if x}
        if card.get("cardClass"):
            allowed.add(str(card["cardClass"]).upper())
        return allowed

    def card_allows_class(self, card: dict[str, Any], hero_class: str) -> bool:
        allowed = self.allowed_classes(card)
        hc = hero_class.upper()
        return hc in allowed or "NEUTRAL" in allowed

    def resolve_for_deck(
        self,
        name: str,
        hero_class: str,
        *,
        dbf_id: int | None = None,
        deck_card_ids: set[str] | None = None,
    ) -> tuple[dict[str, Any] | None, bool]:
        """Resolve a card entry or card name, returning (card_dict, is_fabled_companion).

        When multiple variants share a name (e.g., Core + Legacy copies), prefers
        Standard-legal and class-legal variants.
        """
        if dbf_id is not None:
            if dbf_id in self.by_dbf:
                return self.by_dbf[dbf_id], False
            comp = self.companion_by_dbf.get(dbf_id)
            if comp is not None and _is_valid_fabled_companion(comp, deck_card_ids or set()):
                return comp, True

        variants = self.by_name.get(name, [])
        if variants:
            ranked = sorted(
                variants,
                key=lambda c: (
                    not (self.card_is_standard(c) and self.card_allows_class(c, hero_class)),
                    not self.card_is_standard(c),
                    not self.card_allows_class(c, hero_class),
                    int(c.get("dbfId") or c.get("dbf_id") or 0),
                ),
            )
            return ranked[0], False

        return None, False

    def find_closest_name(self, query: str, hero_class: str | None = None) -> tuple[str | None, float]:
        """Return (closest_card_name, similarity_ratio) using SequenceMatcher."""
        if not query or not self._all_names:
            return None, 0.0

        # Exact case-insensitive match is an immediate typo hit
        lower_hits = self.by_lower.get(query.lower())
        if lower_hits:
            if hero_class:
                for c in lower_hits:
                    if self.card_is_standard(c) and self.card_allows_class(c, hero_class):
                        return c["name"], 0.99
            return lower_hits[0]["name"], 0.99

        candidates = self._all_names
        if hero_class:
            preferred = [
                n for n in self._all_names
                if any(self.card_is_standard(c) and self.card_allows_class(c, hero_class) for c in self.by_name[n])
            ]
            if preferred:
                close_pref = difflib.get_close_matches(query, preferred, n=1, cutoff=0.6)
                if close_pref:
                    ratio = difflib.SequenceMatcher(None, query.lower(), close_pref[0].lower()).ratio()
                    return close_pref[0], ratio

        close_all = difflib.get_close_matches(query, candidates, n=1, cutoff=0.55)
        if close_all:
            ratio = difflib.SequenceMatcher(None, query.lower(), close_all[0].lower()).ratio()
            return close_all[0], ratio

        # Fallback case-insensitive scan if capitalization differs heavily
        q_low = query.lower()
        best_name: str | None = None
        best_ratio = 0.0
        for cand in candidates:
            ratio = difflib.SequenceMatcher(None, q_low, cand.lower()).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_name = cand
        return best_name, best_ratio

    def get_runes(self, card: dict[str, Any]) -> dict[str, int]:
        dbf = card.get("dbfId") or card.get("dbf_id")
        raw_meta = self.extra_by_dbf.get(int(dbf), {}) if dbf is not None else {}
        return dict(card.get("runeCost") or raw_meta.get("runeCost") or {})

    def get_spell_school(self, card: dict[str, Any]) -> str | None:
        dbf = card.get("dbfId") or card.get("dbf_id")
        raw_meta = self.extra_by_dbf.get(int(dbf), {}) if dbf is not None else {}
        return card.get("spellSchool") or raw_meta.get("spellSchool")


def _is_valid_fabled_companion(comp: dict[str, Any], deck_card_ids: set[str]) -> bool:
    comp_id = comp.get("id") or ""
    if not comp_id:
        return False
    return any(comp_id.startswith(parent_id + "t") for parent_id in deck_card_ids)


@lru_cache(maxsize=1)
def get_default_db() -> CardDatabase:
    """Load and cache the repository's card database."""
    if CARDS_PATH.exists():
        cards = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    elif RAW_COLLECTIBLE_PATH.exists():
        cards = json.loads(RAW_COLLECTIBLE_PATH.read_text(encoding="utf-8"))
    else:
        raise FileNotFoundError(f"Card database not found at {CARDS_PATH}")

    all_cards = json.loads(RAW_ALL_PATH.read_text(encoding="utf-8")) if RAW_ALL_PATH.exists() else None
    extra_by_dbf: dict[int, dict[str, Any]] = {}
    if RAW_COLLECTIBLE_PATH.exists():
        for raw in json.loads(RAW_COLLECTIBLE_PATH.read_text(encoding="utf-8")):
            dbf = raw.get("dbfId")
            if dbf is not None:
                extra_by_dbf[int(dbf)] = raw
    return CardDatabase(cards, all_cards=all_cards, extra_by_dbf=extra_by_dbf)


def _db_from_arg(cards_db: CardDatabase | list[dict[str, Any]] | None) -> CardDatabase:
    if cards_db is None:
        return get_default_db()
    if isinstance(cards_db, CardDatabase):
        return cards_db
    return CardDatabase(cards_db)


def check_start_of_game_conditions(
    deck: dict[str, Any],
    *,
    cards_db: CardDatabase | list[dict[str, Any]] | None = None,
) -> list[str]:
    """Check conditional Start of Game deckbuilding restrictions (strategic warnings).

    Covers Standard Start-of-Game cards:
      - Chef Neth'rek (all cards cost <= 3)
      - Mug'Zee (no spells OR no other minions)
      - Hamuul Runetotem (all spells must be Nature)
    """
    db = _db_from_arg(cards_db)
    hero_class = str(deck.get("hero_class", "")).upper()
    resolved_cards: list[dict[str, Any]] = []
    for entry in deck.get("cards", []):
        card, _ = db.resolve_for_deck(
            entry.get("name", ""),
            hero_class,
            dbf_id=entry.get("dbf_id"),
        )
        if card is not None:
            resolved_cards.append(card)

    names = {c.get("name") for c in resolved_cards}
    warnings: list[str] = []

    if "Chef Neth'rek" in names:
        over_cost = [f"{c['name']} ({c.get('cost')})" for c in resolved_cards if (c.get("cost") or 0) > 3]
        if over_cost:
            warnings.append(
                "Start of Game condition broken for 'Chef Neth'rek' (all cards must cost 3 or less): "
                + ", ".join(over_cost)
            )

    if "Mug'Zee" in names:
        spells = [c["name"] for c in resolved_cards if c.get("type") == "SPELL"]
        other_minions = [
            c["name"] for c in resolved_cards
            if c.get("type") == "MINION" and c.get("name") != "Mug'Zee"
        ]
        if spells and other_minions:
            warnings.append(
                f"Start of Game condition broken for 'Mug'Zee' (must have no spells or no other minions; "
                f"found {len(spells)} spell card(s) and {len(other_minions)} other minion card(s))."
            )

    if "Hamuul Runetotem" in names:
        non_nature = [
            c["name"] for c in resolved_cards
            if c.get("type") == "SPELL" and db.get_spell_school(c) != "NATURE"
        ]
        if non_nature:
            warnings.append(
                "Start of Game condition broken for 'Hamuul Runetotem' (all spells must be Nature): "
                + ", ".join(non_nature)
            )

    return warnings


def validate_deck(
    deck: dict[str, Any],
    *,
    cards_db: CardDatabase | list[dict[str, Any]] | None = None,
    strict_start_of_game: bool = False,
) -> dict[str, Any]:
    """Validate a deck dict against all Hearthstone Standard deckbuilding rules.

    Returns:
        {
            "is_legal": bool,
            "errors": list[str],
            "hallucinated_cards": list[str],
            "typos": list[dict[str, Any]],
            "warnings": list[str],
        }
    """
    db = _db_from_arg(cards_db)
    errors: list[str] = []
    hallucinated: list[str] = []
    typos: list[dict[str, Any]] = []

    hero_class = str(deck.get("hero_class", "")).upper()
    if hero_class not in HERO_DBF_IDS:
        errors.append(f"Invalid hero_class: {hero_class!r}.")

    deck_format = str(deck.get("format", "STANDARD")).upper()
    if deck_format != "STANDARD":
        errors.append(f"Invalid format {deck_format!r}: only 'STANDARD' is supported.")

    entries = deck.get("cards")
    if not isinstance(entries, list):
        errors.append("Deck 'cards' must be a list.")
        return {
            "is_legal": False,
            "errors": errors,
            "hallucinated_cards": hallucinated,
            "typos": typos,
            "warnings": [],
        }

    # Collect known card IDs in deck first so Fabled companions can verify their parent card.
    deck_card_ids: set[str] = set()
    for entry in entries:
        dbf = entry.get("dbf_id")
        if dbf is not None and int(dbf) in db.by_dbf:
            cid = db.by_dbf[int(dbf)].get("id")
            if cid:
                deck_card_ids.add(cid)
        elif entry.get("name") in db.by_name:
            for c in db.by_name[entry["name"]]:
                if c.get("id"):
                    deck_card_ids.add(c["id"])

    total_cards = 0
    counts_by_name: dict[str, int] = defaultdict(int)
    seen_dbfs: set[int] = set()
    resolved_for_deck: list[tuple[dict[str, Any], int, bool]] = []

    for entry in entries:
        name = str(entry.get("name", ""))
        dbf_raw = entry.get("dbf_id")
        dbf_id = int(dbf_raw) if dbf_raw is not None else None
        count = int(entry.get("count", 0))

        if count <= 0:
            errors.append(f"Invalid copy count {count} for '{name}'.")
            continue

        total_cards += count
        if dbf_id is not None:
            if dbf_id in seen_dbfs:
                errors.append(f"Duplicate dbf_id {dbf_id} ('{name}') listed separately.")
            seen_dbfs.add(dbf_id)

        card, is_companion = db.resolve_for_deck(
            name,
            hero_class,
            dbf_id=dbf_id,
            deck_card_ids=deck_card_ids,
        )
        if card is None:
            closest, ratio = db.find_closest_name(name, hero_class=hero_class)
            if closest and ratio >= TYPO_SIMILARITY_THRESHOLD:
                errors.append(
                    f"Unknown card '{name}' (likely typo for '{closest}', similarity={ratio:.2f})."
                )
                typos.append({"input": name, "suggestion": closest, "similarity": round(ratio, 3)})
            else:
                errors.append(f"Hallucinated/non-existent card '{name}' (not in card database).")
            if name not in hallucinated:
                hallucinated.append(name)
            continue

        if card.get("name") and name and card["name"] != name:
            errors.append(f"Card name mismatch for dbf_id={dbf_id}: got '{name}', expected '{card['name']}'.")

        if not db.card_is_standard(card):
            errors.append(f"Card '{card['name']}' (set={card.get('set')}) is not legal in Standard.")
            if card["name"] not in hallucinated:
                hallucinated.append(card["name"])

        if hero_class in HERO_DBF_IDS and not db.card_allows_class(card, hero_class):
            errors.append(
                f"Class illegality: '{card['name']}' ({sorted(db.allowed_classes(card))}) "
                f"cannot be used in a {hero_class} deck."
            )

        counts_by_name[card["name"]] += count
        resolved_for_deck.append((card, count, is_companion))

    if total_cards != TOTAL_DECK_SIZE:
        errors.append(f"Deck has {total_cards} cards; expected exactly {TOTAL_DECK_SIZE}.")

    # Copy limits per card name
    card_meta_by_name = {c["name"]: c for c, _, _ in resolved_for_deck}
    for cname, total_cnt in counts_by_name.items():
        meta = card_meta_by_name[cname]
        rarity = str(meta.get("rarity") or "").upper()
        max_copies = 1 if rarity == "LEGENDARY" else 2
        if total_cnt > max_copies:
            label = "Legendary card" if max_copies == 1 else "card"
            errors.append(
                f"Too many copies of {label} '{cname}': {total_cnt} (max {max_copies})."
            )

    # Death Knight 3-Rune rule
    if hero_class == "DEATHKNIGHT":
        max_b = max_f = max_u = 0
        rune_cards: list[str] = []
        for card, _, _ in resolved_for_deck:
            rc = db.get_runes(card)
            if rc:
                b, f, u = int(rc.get("blood", 0)), int(rc.get("frost", 0)), int(rc.get("unholy", 0))
                if b or f or u:
                    rune_cards.append(f"{card['name']} (B{b}/F{f}/U{u})")
                max_b = max(max_b, b)
                max_f = max(max_f, f)
                max_u = max(max_u, u)
        if max_b + max_f + max_u > 3:
            errors.append(
                f"Death Knight rune limit exceeded (B={max_b}, F={max_f}, U={max_u}, total={max_b+max_f+max_u} > 3): "
                + ", ".join(rune_cards)
            )

    # Old God limit (max 1 Old God per deck)
    old_gods = [
        card["name"]
        for card, _, _ in resolved_for_deck
        if card.get("name") in OLD_GOD_NAMES or str(card.get("text", "")).startswith("Old God")
    ]
    if len(old_gods) > 1:
        errors.append(f"At most 1 Old God allowed per deck; found: {', '.join(old_gods)}.")

    warnings = check_start_of_game_conditions(deck, cards_db=db)
    if strict_start_of_game:
        errors.extend(warnings)

    return {
        "is_legal": len(errors) == 0 and len(hallucinated) == 0,
        "errors": errors,
        "hallucinated_cards": hallucinated,
        "typos": typos,
        "warnings": warnings,
    }


def apply_changes(
    deck: dict[str, Any],
    changes: list[dict[str, str]],
    *,
    cards_db: CardDatabase | list[dict[str, Any]] | None = None,
    strict_start_of_game: bool = False,
) -> dict[str, Any]:
    """Apply up to 3 single-card changes to `deck` and validate the resulting deck.

    Returns the dict expected by `src/pipeline.py`:
        {
            "is_legal": bool,
            "errors": list[str],
            "hallucinated_cards": list[str],
            "final_deck_code": str | None,
        }
    """
    db = _db_from_arg(cards_db)
    errors: list[str] = []
    hallucinated: list[str] = []

    if not isinstance(changes, list):
        return {
            "is_legal": False,
            "errors": ["'changes' must be a list."],
            "hallucinated_cards": [],
            "warnings": [],
            "final_deck_code": None,
        }

    if len(changes) > MAX_CHANGES:
        errors.append(f"Too many changes: {len(changes)} (maximum allowed is {MAX_CHANGES}).")

    hero_class = str(deck.get("hero_class", "")).upper()

    # Working copy of deck entries keyed by dbf_id (or name fallback)
    working: dict[int | str, dict[str, Any]] = {}
    name_to_key: dict[str, int | str] = {}
    deck_card_ids: set[str] = set()
    for entry in deck.get("cards", []):
        dbf = entry.get("dbf_id")
        key: int | str = int(dbf) if dbf is not None else entry["name"]
        working[key] = {"dbf_id": entry.get("dbf_id"), "name": entry["name"], "count": int(entry["count"])}
        name_to_key[entry["name"]] = key
        if dbf is not None and int(dbf) in db.by_dbf:
            cid = db.by_dbf[int(dbf)].get("id")
            if cid:
                deck_card_ids.add(cid)

    for idx, ch in enumerate(changes[:MAX_CHANGES]):
        if not isinstance(ch, dict):
            errors.append(f"changes[{idx}] must be an object with 'remove' and 'add'.")
            continue
        rem_name = str(ch.get("remove", "")).strip()
        add_name = str(ch.get("add", "")).strip()

        if not rem_name or not add_name:
            errors.append(f"changes[{idx}] must have non-empty 'remove' and 'add' card names.")
            continue

        # 1) Process removal
        rem_key = name_to_key.get(rem_name)
        if rem_key is None or working[rem_key]["count"] <= 0:
            # Check whether `rem_name` is a nonexistent card vs simply not in deck
            if rem_name not in db.by_name and rem_name not in db.companion_by_name:
                closest, ratio = db.find_closest_name(rem_name, hero_class=hero_class)
                if closest and ratio >= TYPO_SIMILARITY_THRESHOLD:
                    errors.append(
                        f"Cannot remove '{rem_name}': card is not in the deck "
                        f"(likely typo for '{closest}', similarity={ratio:.2f})."
                    )
                else:
                    errors.append(f"Cannot remove '{rem_name}': card does not exist and is not in the deck.")
                if rem_name not in hallucinated:
                    hallucinated.append(rem_name)
            else:
                errors.append(f"Cannot remove '{rem_name}': card is not present in the deck (or not enough copies).")
        else:
            rem_entry = working[rem_key]
            rem_dbf = rem_entry.get("dbf_id")
            if rem_dbf is not None and int(rem_dbf) in db.companion_by_dbf:
                errors.append(
                    f"Cannot remove Fabled companion token '{rem_name}' independently of its Fabled Legendary."
                )
            else:
                rem_entry["count"] -= 1
                if rem_entry["count"] == 0:
                    del working[rem_key]
                    del name_to_key[rem_name]

        # 2) Process addition
        add_card, _ = db.resolve_for_deck(add_name, hero_class)
        if add_card is None:
            if add_name in db.companion_by_name:
                errors.append(f"Cannot add '{add_name}': non-collectible Fabled companion cards cannot be added directly.")
            else:
                closest, ratio = db.find_closest_name(add_name, hero_class=hero_class)
                if closest and ratio >= TYPO_SIMILARITY_THRESHOLD:
                    errors.append(
                        f"Cannot add unknown card '{add_name}' (likely typo for '{closest}', similarity={ratio:.2f})."
                    )
                else:
                    errors.append(f"Cannot add hallucinated/non-existent card '{add_name}' (not in card database).")
                if add_name not in hallucinated:
                    hallucinated.append(add_name)
            continue

        add_dbf = int(add_card.get("dbfId") or add_card.get("dbf_id"))
        if add_dbf in working:
            working[add_dbf]["count"] += 1
        elif add_card["name"] in name_to_key:
            existing_key = name_to_key[add_card["name"]]
            working[existing_key]["count"] += 1
        else:
            working[add_dbf] = {"dbf_id": add_dbf, "name": add_card["name"], "count": 1}
            name_to_key[add_card["name"]] = add_dbf

    updated_deck = dict(deck)
    updated_deck["cards"] = list(working.values())

    deck_check = validate_deck(
        updated_deck,
        cards_db=db,
        strict_start_of_game=strict_start_of_game,
    )

    for err in deck_check["errors"]:
        if err not in errors:
            errors.append(err)
    for hc in deck_check["hallucinated_cards"]:
        if hc not in hallucinated:
            hallucinated.append(hc)

    is_legal = len(errors) == 0 and len(hallucinated) == 0
    final_deck_code: str | None = None
    if is_legal:
        try:
            final_deck_code = encode(updated_deck)
        except Exception as exc:  # noqa: BLE001
            is_legal = False
            errors.append(f"Failed to encode final deck code: {exc}")

    return {
        "is_legal": is_legal,
        "errors": errors,
        "hallucinated_cards": hallucinated,
        "warnings": list(deck_check.get("warnings", [])),
        "final_deck_code": final_deck_code,
    }
