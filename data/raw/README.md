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
