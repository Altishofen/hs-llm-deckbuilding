# Raw card data (`data/raw/`)

| Field | Value |
|---|---|
| File | `cards.collectible.json` |
| Source | HearthstoneJSON, `https://api.hearthstonejson.com/v1/latest/enUS/cards.collectible.json` |
| Pinned URL (same file, never changes) | `https://api.hearthstonejson.com/v1/260263/enUS/cards.collectible.json` |
| Build | 260263 |
| Server `Last-Modified` | 2026-12-10 19:38:48 UTC (after patch 37.2.2) |
| Downloaded | 2026-12-11 / 2026-12-12 (two independent downloads, identical file) |
| Size | 3,376,700 bytes, 8,342 collectible cards (all sets, Standard and Wild, incl. hero skins) |
| SHA-256 | `e2cbc756b49ba3b153699b2b26336f55f588efc03bdac6e788ad12bb22fcfe67` |

Sanity check: Mastermind Yogg-Saron costs 10 mana in this file, so the 37.2.2 balance changes are included.

> This file is never edited by hand. In Phase 2, `scripts/build_cards.py` builds `data/cards.json` from it (it never downloads a fresh copy).
> To verify your copy: `shasum -a 256 data/raw/cards.collectible.json` must print the SHA-256 above.

## `cards.json` (all cards, incl. non-collectible)

| Field | Value |
|---|---|
| Source | `https://api.hearthstonejson.com/v1/260263/enUS/cards.json` (same build 260263) |
| Downloaded | 2026-12-15 |
| Size | 10,035,095 bytes |
| SHA-256 | `14906d398c0faf4765a477a7059c743505997d2c99b4dd3b02f5007a9adab334` |
| Used for | Only by `scripts/build_decks.py`, to look up **Fabled companion** cards. A Fabled legendary (e.g. Logosh Warrior's TIME_850) adds 2 non-collectible cards to the deck code, so they are not in `cards.collectible.json`. |

## `decks_selected.csv`

The 24 meta decks picked on 2026-12-15 from HSMonk (Diamond–Legend, last 3 days = 12–15 Dec, all after patch 37.2.2), see `docs/data_sources.md`. Input of `scripts/build_decks.py`.

## `hsmonk_lists_2026-12-29.csv`

The most played deck lists on `hsmonk.com/decks`, collected on 2026-12-29 (see `docs/data_sources.md`, section 11). One row per list and window: `archetype, list_id, period, rank, games, winrate (%), deck_code`. The list's page is `https://hsmonk.com/decks/<list_id>`. Input of `scripts/build_meta_variants.py` and `scripts/build_card_stats.py`.
