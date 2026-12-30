# Validator Rules (`docs/validator_rules.md`)

**Owner:** R2 (Validator & Tools)  
**Status:** Stage 2 implemented (`src/deckcodes.py`, `src/validator.py`, `tests/`) — aligned with post-tutorship decisions  

This document summarizes the deckbuilding rules enforced by `src/validator.py` and `src/deckcodes.py`. `src/pipeline.py` automatically imports `from src.validator import apply_changes`.

---

## 1. Hard Deck Legality Rules

A deck fails validation (`is_legal = False`) if any of the following rules are violated:

1. **Deck Size:** Following the post-tutorship decision to exclude deck-size-altering cards (e.g., `Timethief Rafaam`), every deck must contain **exactly 30 cards** (`sum(count) == 30`).
2. **Card Existence & Name Resolution:**
   - Every card name must match an English `name` entry in `data/cards.json`.
   - When multiple variants share the same name (e.g., Core vs. Legacy/Vanilla printings), the validator prioritizes `is_standard=True` and class-legal copies.
   - Missing card names are matched via `difflib.SequenceMatcher` (threshold `>= 0.80`) to distinguish likely typos (`likely typo for '...'`) from completely hallucinated names; both are reported in `errors` and added to `hallucinated_cards`.
   - *Fabled companion handling:* Six meta decks in `data/decks.json` (`D007`, `D013`, `D016`, `D017`, `D020`, `D023`) include non-collectible Fabled companion tokens (`data/raw/cards.json`). They are accepted when their parent Fabled Legendary is present in the deck, but cannot be independently added or removed by the LLM.
3. **Copy Limits:** At most **2 copies** per non-Legendary card, and at most **1 copy** per `LEGENDARY` card.
4. **Class Legality:** Every card must belong to the deck's `hero_class` or `NEUTRAL`, or include `hero_class` in its multi-class `classes` list.
5. **Standard Format Legality:** Every card must have `is_standard == True`.
6. **Death Knight 3-Rune Rule:** For `hero_class == "DEATHKNIGHT"`, `runeCost` metadata from `data/raw/cards.collectible.json` enforces `max(blood) + max(frost) + max(unholy) <= 3`.
7. **Old God Limit:** At most **1 Old God** per deck (`C'Thun, Eye of the Empire`, `N'Zoth, Dream's End`, `Y'Shaarj, Titan Bane`, `Mastermind Yogg-Saron`).

---

## 2. Applying LLM Changes (`apply_changes`)

`apply_changes(deck, changes, *, strict_start_of_game=False)` accepts at most **3 changes** (each `{remove, add, reason}` entry swaps 1 copy; the removed card must exist in the deck) and returns:

```python
{
  "is_legal": True/False,
  "errors": ["..."],
  "hallucinated_cards": ["..."],
  "warnings": ["..."],
  "final_deck_code": "AAEBA..."  # None if is_legal is False
}
```

When legal, `final_deck_code` is re-encoded via `src/deckcodes.py` (preserving sideboards such as `Commander Beatrix` in `D017` while the sideboard owner remains in the deck).

---

## 3. Conditional *Start of Game* Rules (`Chef Neth'rek`, `Mug'Zee`, `Hamuul Runetotem`)

`check_start_of_game_conditions(deck)` validates conditional deckbuilding triggers:
- `Chef Neth'rek`: all cards in the deck must cost `<= 3` mana.
- `Mug'Zee`: the deck must contain either no spells or no other minions.
- `Hamuul Runetotem`: all spells in the deck must belong to the `NATURE` spell school.

- **Default (`strict_start_of_game=False`):** Violations are returned in `warnings` rather than `errors` so intentional strategic flaws in corrupted decks (`C002`, `C003`) are not leaked back to the LLM during the feedback loop.
- **Strict mode (`strict_start_of_game=True`):** Violations are promoted to hard `errors` and fed back to the LLM.
