# Corrupted Decks — Plan and Reproduction (`docs/corrupted_decks_plan.md`)

**Owner:** R4 (Prompt + game expert) · **Status:** Stage 2 proposal, 15 Dec 2026 — card-level choices to be confirmed by R4 as game expert.
**Deliverable:** `data/corrupted_decks.json` (`C001`–`C010`), built by `scripts/build_corrupted_decks.py` from `data/raw/corrupted_decks_spec.json`.

---

## 1. Purpose

Corrupted decks are the ground truth for RQ1 and RQ2: we take a competitive meta deck, swap a few good cards for bad ones, and check whether the LLM finds the bad cards and recovers the original deck.

The relevant metrics are defined in `docs/metrics.md`:
- **bad-card recall** = cards the LLM removes that are in `corruption.inserted` / all inserted copies
- **bad-card precision** = bad cards removed / all cards the LLM removes
- **original recovery** = cards the LLM re-adds that are in `corruption.removed` / all removed copies
- **winrate delta** = mean winrate of added cards − removed cards
- **human rating** (blind, 1–5): weakness accuracy, substitution quality, strategic fit

"Close to the meta" = original recovery (and exact restoration: all inserted removed and all originals re-added). "Makes sense" = the blind human rating.

## 2. Decisions (15 Dec 2026)

- **10 corrupted decks** `C001`–`C010`, each from a different original meta deck in `data/decks.json`; each original is corrupted once.
- **10 originals across 9 classes and all game plans:** 3 slow control decks (Quest Priest, Yogg Warrior, Blood DK), ramp/combo (C'Thun Druid), midrange (Zee Shaman, Void C'Thun DH, Holy Paladin), aggro/burn (Chef Druid, Burn Mage, Zoolock). Druid appears twice on purpose: slow C'Thun Druid + fast Chef Druid.
- **2–3 card copies swapped per deck.** The LLM may suggest at most 3 changes (`FORMATS.md`), so every deck can be fully restored in principle. All 10 decks use exactly 3 copies.
- **Three bad-card categories, mixed across the decks:**
  - `curve_breaker` (4 copies): an expensive card replaces a cheap card, breaking the mana curve (e.g. a 9–10 cost card in an aggro deck).
  - `no_synergy` (14 copies): a card that looks usable by cost/type but does not fit the deck's plan (no C'Thun synergy, no Lifesteal, no Aura synergy, or it switches off a Start of Game condition / removes the Quest card).
  - `weak` (12 copies): an obviously weak or vanilla card at a similar cost.
- **Originals excluded:** the 6 decks with Fabled companion cards (D007, D013, D016, D017, D020, D023 — companions are not in `data/cards.json`) and the sideboard deck D017. The builder rejects such originals, so the swaps only involve plain collectible cards.
- **No leak:** the corrupted deck keeps the original `name`, `hero_class`, `stats` and `patch`; only `cards` and `deck_code` change. `corruption` is never passed to the LLM (`render_prompt`), and the rationale is stored only for evaluation.
- **`stats` is copied from the original** (the corrupted deck has no tracker statistics of its own). It is not used by the prompt or the metrics.

## 3. The 10 corrupted decks (proposal)

| ID | Original | Class | Swaps (count × removed → added) | Category |
|---|---|---|---|---|
| C001 | D001 C'Thun Druid | DRUID | 2× Spawn of C'Thun → 2× Sen'jin Shieldmasta; 1× Fyrakk the Blazing → 1× Mayor Noggenfogger | no_synergy, weak |
| C002 | D003 Chef Druid | DRUID | 1× Dreambound Raptor → 1× Fyrakk the Blazing; 2× Spiteful Chef → 2× Alarm-o-Matic | curve_breaker, weak |
| C003 | D002 Zee Shaman | SHAMAN | 1× Glacial Shard → 1× Lightning Bolt; 1× Fire Fly → 1× Sleepy Dragon; 1× Wailing Vapor → 1× Gullible Guard | no_synergy, curve_breaker, weak |
| C004 | D005 Quest Priest | PRIEST | 1× Reach Equilibrium → 1× Flash Heal; 2× Medivh's Triumph → 2× Stranglethorn Tiger | no_synergy, weak |
| C005 | D006 Yogg Warrior | WARRIOR | 1× Living Flame → 1× Lorewalker Cho; 2× Mother Duck → 2× Sen'jin Shieldmasta | no_synergy, weak |
| C006 | D008 Void C'Thun DH | DEMONHUNTER | 2× Spawn of C'Thun → 2× Chronicle Keeper; 1× Tentacle Lash → 1× Defiled Spear | no_synergy, no_synergy |
| C007 | D009 Blood DK | DEATHKNIGHT | 2× Grafted Knight → 2× Faerie Dragon; 1× Hideous Husk → 1× Boulderfist Ogre | no_synergy, weak |
| C008 | D011 Holy Paladin | PALADIN | 2× Manifested Timeways → 2× Sen'jin Shieldmasta; 1× Ursol → 1× Sleepy Dragon | no_synergy, weak |
| C009 | D012 Burn Mage | MAGE | 2× Time-Twisted Seer → 2× Elven Archer; 1× Violet Spellwing → 1× Stormwind Champion | weak, curve_breaker |
| C010 | D018 Zoolock | WARLOCK | 1× Twilight Egg → 1× Twisting Nether; 2× Ritual of C'Thun → 2× Mortal Coil | curve_breaker, no_synergy |

Some corruptions break a **Start of Game condition** on purpose: C002 adds a 10-mana card to Chef Druid (Chef Neth'rek needs every card to cost (3) or less) and C003 adds a spell to Zee Shaman (Mug'Zee gives Zee's Hero Power only if the deck has no spells). These decks stay *legal* for the validator, but the condition is a strategic mistake — exactly the kind of weakness the LLM should notice. `docs/validator_rules.md` §3 classifies these as strategic errors, not hard errors.

> **Pending tutor decision:** the team may move Start-of-Game cards (Chef Neth'rek, Mug'Zee, ...) into the validator as hard rules. If the validator starts flagging broken Start-of-Game conditions, C002 and C003 are no longer "legal but strategically wrong": the feedback loop would tell the LLM to fix them. Revisit these two swaps in the spec after the tutor's answer.

The exact one-line reason for every swap is in `data/raw/corrupted_decks_spec.json`. The builder copies the reasons into `corruption.rationale`, prefixed with the category: `[no_synergy] ... [weak] ...`.

## 4. Files and how to reproduce

| File | Role |
|---|---|
| `data/raw/corrupted_decks_spec.json` | hand-written spec: deck id, original deck id, swaps (remove, add, counts, category, reason) |
| `scripts/build_corrupted_decks.py` | builder: applies the swaps, checks the deck rules, encodes the new deck code, writes the output |
| `data/corrupted_decks.json` | generated deliverable (do not edit by hand) |
| `tests/test_corrupted_decks.py` | tests: builder reproduces the file, swaps are consistent, decks legal/Standard, prompts do not leak corruption |

```bash
python scripts/build_cards.py            # data/cards.json (if not present)
python scripts/build_decks.py            # data/decks.json (if not present)
python scripts/build_corrupted_decks.py  # data/corrupted_decks.json
python scripts/check_formats.py          # schema + 30-card check
python -m unittest discover -s tests     # all tests
```

The builder is deterministic: the same spec and input files give the same bytes. To change a swap, edit the spec and re-run `build_corrupted_decks.py` — never edit `data/corrupted_decks.json` by hand.

What the builder checks (and refuses to write on any error):
- the original deck exists, is a plain 30-card Standard deck code with no sideboard and no Fabled companion cards;
- every `remove` card is in the original deck and there are enough copies;
- every `add` card is Standard-legal (`is_standard`), belongs to the deck's class or is NEUTRAL, is not a HERO or Fabled card, and respects copy limits (max 2, Legendary max 1);
- `remove_count == add_count`, and 2–3 copies are changed per deck;
- the final deck has exactly 30 cards and passes copy-limit / class / Standard checks;
- the new deck code re-encodes and round-trips to the same card counts (`hearthstone.deckstrings`);
- the result matches `schemas/deck.schema.json`.

The output object follows `docs/FORMATS.md` and `schemas/deck.schema.json`:

```json
{
  "deck_id": "C001",
  "deck_code": "AAECAZICC...",
  "name": "C'Thun Druid",
  "hero_class": "DRUID",
  "format": "STANDARD",
  "cards": [ {"dbf_id": 69550, "name": "Innervate", "count": 2}, ... ],
  "stats": { ... same as D001 ... },
  "patch": "37.2.2",
  "corruption": {
    "original_deck_id": "D001",
    "removed": [ {"dbf_id": 132347, "name": "Spawn of C'Thun", "count": 2}, ... ],
    "inserted": [ {"dbf_id": 69542, "name": "Sen'jin Shieldmasta", "count": 2}, ... ],
    "rationale": "[no_synergy] ... [weak] ..."
  }
}
```

## 5. How the corrupted decks are evaluated

- For each corrupted deck the pipeline runs like on any deck: `python -m src.pipeline --model <m> --prompt <p> --decks data/corrupted_decks.json`.
- `corruption.removed` / `corruption.inserted` are the ground truth for the R5 metrics (recall, precision, original recovery) and for `ΔWR`.
- Because the LLM may make at most 3 changes, an **exact restoration** is possible: the ceiling is recall = 1, recovery = 1.
- The human rating is blind (model and prompt hidden, order shuffled), as in `docs/metrics.md`.

## 6. Open points

- R4 confirms (or changes) the card-level swaps in the spec and re-runs the builder. The rationale text is a proposal.
- R2's validator must accept `data/corrupted_decks.json` like `data/decks.json` (same schema; `corruption` is ignored for legality).
- The 40-card / sideboard question is with the tutor; these 10 corrupted decks stay 30-card and sideboard-free, consistent with the 24 meta decks.
