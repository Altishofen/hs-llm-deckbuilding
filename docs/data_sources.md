# Data sources and meta period (R1, Phase 1)

Last updated: 29 December 2026 · Owner: R1 (Zeynep) · Deck selection criteria together with R4

## 1. Card database

| Field | Value |
|---|---|
| Source | HearthstoneJSON, `https://api.hearthstonejson.com/v1/latest/enUS/cards.collectible.json` |
| File | `data/raw/cards.collectible.json` |
| Locale | enUS |
| Downloaded | 11–12 December 2026 (identical file, see `data/raw/README.md`) |
| Build | 260263 (server Last-Modified: 10 December 2026, after patch 37.2.2; 8,342 cards) |
| SHA-256 | `e2cbc756b49ba3b153699b2b26336f55f588efc03bdac6e788ad12bb22fcfe67` |

The `latest` URL changes with every patch. The same file is pinned at
`https://api.hearthstonejson.com/v1/260263/enUS/cards.collectible.json`.
`scripts/build_cards.py` always builds `data/cards.json` from this raw file, never from a fresh download.

- **Scope:** all collectible enUS cards (8,342), Standard and Wild sets, no tokens, hero powers or enchantments. The file has no Standard flag; `build_cards.py` adds `is_standard` from the set list below.
- **Fields kept in `data/cards.json` (see `FORMATS.md`):** `dbfId`, `id`, `name`, `cardClass`, `classes`, `cost`, `attack`, `health`, `type`, `rarity`, `set`, `text`, `mechanics` + computed `is_standard`.
- **Standard sets (patch 37.2.2):** `CORE`, `EVENT`, `EMERALD_DREAM`, `THE_LOST_CITY`, `TIME_TRAVEL`, `CATACLYSM`, `ESCAPEFROM_VIOLET_HOLD`, `BE` (Reign of the Black Empire). Source: [Standard format, Hearthstone Wiki](https://hearthstone.wiki.gg/wiki/Standard_format). Used by `scripts/build_cards.py`: 1,328 Standard cards out of 7,543 (hero skins dropped).

## 2. Meta period

- **Chosen period:** Standard, patch **37.2.2** (live since **10 December 2026**).
- **Frozen card data:** we use the card file downloaded on 12 December 2026 (build 260263) for the whole project and do not follow later patches. Even if a new patch changes cards, our dataset, validator and prompts stay on 37.2.2.
- **Why:** the last expansion (Reign of the Black Empire, 20 October 2026) and two balance patches (37.0.2 on 3 November, 37.2.2 on 10 December) are behind us, so the meta is settled. The next rotation is in March 2027, after our project. The free HSReplay view also shows exactly this patch ("Hearthstone 37.2.2").
- **One rule for deck data:** deck winrates and card stats must also come from 37.2.2. Sites switch to the new patch when it comes out (37.4, expected 22 December 2026 or 12 January 2027), so we collect all decks and stats **before 21 December 2026** and record when each was retrieved.
- Sources: [37.2.2 patch notes](https://hearthstone.blizzard.com/en-us/news/24323167/3722-patch-notes), [patch calendar](https://senseos.gg/guides/hearthstone/when-is-the-next-patch/)

## 3. HSReplay: what is free (checked 12 December 2026, not signed in)

| Data | Free? | Notes |
|---|---|---|
| Deck list (Ranked Standard) | Yes | Archetype name, **winrate**, **number of games**, average duration. About 57 decks / 39,000 games. |
| Deck code | Yes | "Copy Deck" button on every deck. |
| Time frame | Default only | Default = "Hearthstone 37.2.2" (our period). Last 3/7/30 days and per-expansion ranges are **Premium**. |
| Rank range | Default only | Default = **Bronze through Gold**. Diamond/Legend are **Premium**. |
| Region, opponent class filters | No | Premium. |
| Per-card table on a deck page | Yes | For each card: **Mulligan WR, Kept %, Drawn WR, Played WR**. |
| Matchups vs archetypes | No | Premium. We use Vicious Syndicate instead (section 10). |
| Card statistics page (`/cards`) | Partly | **% of decks, Avg. copies, Deck winrate** are free. Time and rank filters are Premium. |

Key limitation: free HSReplay data is low rank (Bronze–Gold). This goes into the report's threats to validity.

## 4. HSGuru (checked by hand 12 December 2026)

HSGuru is fully free (no Premium tier for these features).

| Data | Free? | Notes |
|---|---|---|
| Period filter | Yes | "37.2.2" is available. |
| Rank filter | Yes | **Diamond–Legend** is available for free. |
| Minimum games filter | Yes | Fixed steps: 50, 100, 200, 400, 800, 1600, 3200, 6400, 12800. |
| Deck code | Yes | Copy icon next to the deck name; copies the deck code plus a link to the deck page (`hsguru.com/deck/<id>`). Tested: a copied code decodes to 30 cards that all exist in our card file. |
| Deck winrate, number of games | Yes | Shown under every deck in the deck list (e.g. "61.0 · Games: 441"), and on the deck page ("Stats"): total winrate and total games, filterable by rank, period and coin. |
| Winrate per opponent class | Yes | Same table, one row per opponent class (winrate + games). |
| Per-card stats | Yes | "Card Stats" button under the deck (`hsguru.com/card-stats?deck_id=<id>&format=2`), filterable by rank, period, opponent, coin. Columns: **Mulligan Impact, Drawn Impact, Not Drawn Impact, Kept Impact**, each with a game count. "Impact" = winrate difference (percentage points) versus the deck's average, not a raw winrate. There is **no "played" winrate** on HSGuru. These stats are **per deck** (only that deck's games). |

Examples (Diamond–Legend, 37.2.2, Min 400): C'Thun Druid 61.8% / 717 games, Chef Druid 60.5% / 2,706 games, Chef Druid 61.0% / 441 games, Zee Shaman 59.9% / 968 games. Most top decks have fewer than 1,000 games at this rank.

## 5. Which field comes from where

| `data/` field | Primary source | Fallback |
|---|---|---|
| Card text, cost, type, class, set (`cards.json`) | HearthstoneJSON | — |
| Deck code | HSGuru (Diamond–Legend, 37.2.2) | HSReplay "Copy Deck" |
| Deck winrate, number of games | HSGuru (Diamond–Legend, 37.2.2) | HSReplay (Bronze–Gold, 37.2.2) |
| Per-card stats (`card_stats.json`) | HSMonk archetype mulligan table: **win rate when drawn** + games (Diamond–Legend, last 3 days; see section 9) | HSGuru card stats: Drawn Impact (checked by hand) |
| Card popularity / deck winrate overall | HSReplay `/cards` | — |

Every record keeps `source`, `rank_range`, `period` and `retrieved_at`. We never mix the two sources in one column.
Note for RQ2 (winrate difference metric): HSGuru gives an impact value (relative to the deck average), HSReplay gives an absolute winrate. We pick one as the main metric and use it for all cards; the other is only a robustness check.

## 6. Deck selection criteria (proposal, to be agreed with R4)

1. Ranked Standard, patch 37.2.2, rank Diamond–Legend, source HSGuru (updated 15 Dec: HSMonk, see section 8).
2. **At least 400 games** per deck (HSGuru "Min 400" filter). At Diamond–Legend most top decks have 400–1,000 games, so the ≥ 1,000 example from the project plan would leave too few decks.
3. **20–25 meta decks (`D001`–`D025`) from at least 8 of the 11 classes**, at most 3 decks per class. Plus 8–10 corrupted decks (`C001`–`C010`) made by R4, so about 30–35 decks in total (≈ 120–140 runs for 2 models × 2 prompts). The project plan suggested 25–30; we use 20–25 because few decks reach 400 games at Diamond–Legend and to keep cost and human rating manageable.
4. **No archetype labels** (team decision, 15 Dec 2026): decks are not tagged aggro/midrange/control/combo, so there is no archetype-mix rule.
5. Two lists of the same class must differ by at least 5 cards, so we do not pick near-duplicates.
6. Ranking: by number of games first, winrate as a tie-breaker. We do not select by winrate, so the dataset is not biased towards only the best decks.
7. Every deck must pass the validator and `scripts/check_formats.py`.
8. In `decks.json`: `patch = "37.2.2"`, `stats.source = "hsguru"`, `stats.collected_at` = retrieval date.

## 7. Open points

- **40-card and sideboard decks:** include Timethief Rafaam (40 cards) or decks with sideboards (e.g. Commander Beatrix)? To be decided by R1 + R4 with R2 (see `validator_rules.md`); default is 30-card decks only.
- **Card stats for cards not in the deck:** solved in Phase 2 with the `overall` value in `card_stats.json` (section 9). A card that appears in no archetype table has no stats; it is reported separately.
- **Main card metric for RQ2:** proposal is HSMonk **win rate when drawn** (`wr_drawn`); to be agreed with R4 and R5.
- **Minimum sample for card stats:** values from fewer than 100 games in hand are marked `low_sample` in `card_stats.json` (HSMonk gives no mulligan advice below 100 either).
- **Limitation for the report:** HSReplay free data is Bronze–Gold only; HSGuru and HSReplay data come only from players who use a deck tracker, not all players; and a card's general winrate does not guarantee the same effect in every deck. Both go into Discussion & Threats.

## 8. Deck collection, 15 December 2026 (update)

- **Source changed to HSMonk** (`hsmonk.com/decks`, free). It uses the same Firestone tracker data as HSGuru, but shows far more games per deck and gives deck codes for every list. In `decks.json` the source is `"other"` (HSMonk is not in the schema enum).
- **Filters:** Standard · Diamond–Legend · **last 3 days (12–15 Dec)**. We did not use "Since the last patch": it showed ~7M games and Yogg Warrior on top, so it clearly includes data from before 37.2.2 (Yogg nerf, 10 Dec). The 3-day window is fully inside 37.2.2.
- **Winrate:** HSMonk shows rounded percentages; we took the exact value from the page's win-rate marker (e.g. 57.64%).
- **Selection:** sorted by games; at least 400 games; one list per archetype name (the most played), max 3 decks per class; 24 decks, all 11 classes. Result in `data/raw/decks_selected.csv`.
- **Excluded on purpose:**
  - *XL Rafaamlock* (3,180 games): 40-card deck (Timethief Rafaam).
  - *Thief Priest* (899 games): 20-card deck (Azalina Soulsever).
  - *N'Zoth Rogue* (633 games): only 3 cards different from Mill Rogue.
  - Decks under 400 games.
- **Fabled cards:** 6 decks contain a Fabled legendary, whose 2 companion cards are non-collectible but in the deck code (e.g. Logosh Warrior: Broll and Valeera, Blood Fighter). `build_decks.py` accepts them; **R2's validator must accept them too.**
- **Sideboard:** Pure Paladin (D017) uses Commander Beatrix's sideboard. The sideboard card is ignored in `cards`; to be confirmed with R2/R4.

## 9. Card stats collection, 15 December 2026

- **Source:** HSMonk archetype pages, `hsmonk.com/meta/<archetype>?period=past-3`, "Mulligan guide" table with opponent = All. Same filters as the decks: Standard · Diamond–Legend · last 3 days (12–15 Dec), fully inside 37.2.2.
- **Why not the card pages (`/cards/<id>`):** they also list win rates per archetype, but only for the last 7 days (includes 2 days before 37.2.2) and the period cannot be changed.
- **Values per card and archetype:** win rate when drawn, win rate in hand after the mulligan, games with the card in hand, kept %, mulligan advice. HSMonk shows whole percentages only, so values have 2 decimals (e.g. 0.58).
- **Archetype = deck:** each of our 24 decks is the most played list of one HSMonk archetype, so stats are stored per `deck_id`. They describe the whole archetype, not only our exact list.
- **Coverage:** every card of all 24 decks has stats (443 of 443 deck–card pairs); the mulligan tables have 368 cards in total (incl. cards from other lists of the same archetype, useful when the LLM adds them). One card was shown under another print (Eredar Deceptor, `TTN_843` vs `CORE_TTN_843`); the script maps it to the deck's print.
- **For cards the LLM adds:** `overall` = mean over all archetypes, weighted by games in hand. A card that appears in no table has no value.
- **Raw data:** `data/raw/hsmonk_mulligan_2026-12-15.txt` (copied from the pages; checksum verified against the page data). Build: `python scripts/build_card_stats.py`.

## 10. Matchup collection, 29 December 2026

- **Source:** Vicious Syndicate, [Data Reaper Report #365](https://www.vicioussyndicate.com/vs-data-reaper-report-365/) (24 December 2026), interactive [matchup chart](https://www.vicioussyndicate.com/drr/matchup-chart-data-reaper-report/), rank group "D4 to L". Free. Win rate, number of games and standard error of every archetype pair with at least 100 games.
- **Why not the other sites:** HSMonk shows matchups per opponent *class* only; HSReplay archetype matchups are Premium; HSGuru has a matchups page, but its bot check blocked our automated visit, so we did not check its content.
- **Period differs from the decks (limitation for the report):** games are from **15–22 December**, the decks and card stats from 12–15 December. Both are version 37.2.2, but on 15 December a hotfix (build 260747) raised **Arcane Seal from 4 to 5 mana**; comparing the two HearthstoneJSON files shows this is the only collectible card that changed. Our card data stays on build 260263 (Arcane Seal = 4). The only deck of ours that runs Arcane Seal is C'Thun Druid (D001), so its matchups describe a weaker version of the deck. Report #364 is not an alternative: it was published on 10 December, before 37.2.2.
- **Rank differs slightly:** Diamond 4–Legend here, Diamond–Legend for the decks.
- **Deck to archetype:** `data/raw/matchup_archetypes.csv`. We compared our lists with the lists vS published in reports #364 and #365 (`shared_cards` = cards in common out of 30, best list). Two of our decks can share one vS archetype (Zee Shaman and Zee C'Thun Shaman; Blood DK and Harold Blood DK) and then have the same matchups. Mill Rogue is matched by name only.
- **No data for Quest Warrior (D022):** the #365 chart has no such archetype; the closest one, Control Warrior, shares only 18 cards. The field is left out instead of using another deck's numbers.
- **Selection rule (`scripts/matchups.py`):** the 3 lowest win rates, below 50%, at least 200 games, mirror excluded.
- **Raw data:** `data/raw/vs_matchups_2026-12-24.csv` (all 895 published pairs; checksum verified against the page). Build: `python scripts/build_decks.py`, then `python scripts/build_corrupted_decks.py` (corrupted decks copy the matchups of their original).

## 11. Meta variants and inclusion rates, 29 December 2026

- **Used for:** I1, S1 and M1 in `metrics.md`. Output: `data/meta_variants.json` and the `inclusion` fields in `data/card_stats.json`.
- **Source:** HSMonk deck pages, `hsmonk.com/decks` (free, Firestone tracker data), the same site as the decks and card stats. HSReplay shows card popularity over all decks only, and HSGuru's bot check blocks automated visits.
- **Period:** 10-29 December, all in patch 37.2.2. The main window is "Since the last patch". HSMonk does not print the start date of this window; we derived it from the number of games: it has 2,674,594 games, "Last 20 days" has 2,893,046, i.e. 18.5 days of games, which is 10 December. (On 15 December the same window still included games from before 37.2.2, see section 8, so we checked again.) "Last 20 days" and "Current season" were not used because they include games from before the patch.
- **Period differs from the decks (limitation for the report):** decks and card stats are from 12-15 December. The hotfix of 15 December (Arcane Seal 4 to 5 mana, section 10) falls inside the new period. Of all collected lists only C'Thun Druid (D001) plays Arcane Seal, in 20 of 20 lists.
- **Collection:** HSMonk shows only the 150 most played lists per filter. To get more variants of small archetypes we combined 3 periods (since the last patch, last 7 days, last 3 days) with 4 rank filters (Diamond-Legend, Diamond, Legend, Competitive = Top 2000 + Diamond 1-4). All are inside Diamond-Legend and 37.2.2. 268 different lists; checksum verified against the page data.
- **Filters:** exactly 30 cards (drops 14 XL Rafaamlock and 11 Thief Priest lists), at least 100 games in one window. Our own 24 decks are in the pool; 21 of them are still on HSMonk with exactly the same cards. Result: 244 lists, 45 archetypes, all 11 classes.
- **Archetype names:** HSMonk's own. Our Godfrey Warlock list (D024) is now filed under Impfernal Warlock, the name Vicious Syndicate also uses. When HSMonk gave one list two names in different windows, we kept the one from the main window.
- **Check:** HSMonk's card pages show "In lists", the share of an archetype's games with the card (last 7 days). We compared 8 card-archetype pairs with our lists of that window, weighted by games: all 8 agree (e.g. Glacial Shard in C'Thun Druid 32% and 32.1%).
- **Few lists (limitation):** 8 of our 24 decks have fewer than 5 lists in their archetype, so their `by_deck` rates are coarse. BFU Vyranoth DK (D010), Infinity Paladin (D015) and Zoolock (D018) have **no other list** besides our own. Yogg Warrior (D006) and Quest Warrior (D022) have 1 other, Holy Paladin (D011) and Godfrey Warlock (D024) 2, N'Zoth Mech Hunter (D023) 3. Proposal: use the lists of the same class for D010, D015 and D018.
- **Bias (limitation):** these are the most played lists, not all lists. A rate of 0 means "in none of the popular lists", not "never played".
- **`wr_drawn` and `wr_in_hand` (open point 1 in `metrics.md`):** the HSMonk page describes `wr_in_hand` as "win rate when in hand after the mulligan". It gives **no definition of "Win rate drawn"**. HSMonk uses Firestone's data, and Firestone's open-source app computes its own "drawn winrate" as (wins drawn + wins in hand after mulligan) / (games drawn + games in hand after mulligan), so opening-hand games are included there ([source code](https://github.com/Zero-to-Heroes/firestone/blob/master/libs/legacy/feature-shell/src/lib/js/components/decktracker/main/constructed-meta-deck-details-card-stats.component.ts)). We could not confirm that HSMonk does the same.
- **Build:** `python scripts/build_meta_variants.py`, then `python scripts/build_card_stats.py`.
