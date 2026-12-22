# Meta Overview — Standard, December 2026 (`docs/meta_overview.md`)

**Owner:** R4 (Prompt + game expert)
**Status:** Week 1 — finalized by R4; card names cross-checked against `data/raw/cards.collectible.json` (downloaded 2026-12-11) and meta facts against tracker data (hsmonk/Firestone, hs-manacost, HSReplay-derived pages, accessed 2026-12-15). Feeds the report's *Dataset* section.

---

## Period: Patch 37.2.2 (*Reign of the Black Empire* expansion · December 2026, Standard)

All decks and card statistics are collected from a single fixed window (mid-December 2026). If a balance patch lands mid-project, the dataset stays frozen to this window.

## The meta in one paragraph

The format is Shaman- and Druid-dominated. **C'Thun Druid** is by far the most played deck (~14–28% play rate depending on rank band/source, ~52–58% winrate), and **Shaman** is the strongest class overall (~57–59% class winrate) on the back of **Zee/Mug Shaman** builds. The highest-winrate qualifying archetype is **Yogg Warrior** (~60% in the Diamond–Legend slice). Winrates and play rates vary noticeably by rank band and region; numbers here are Diamond–Legend unless noted.

## Prominent classes and archetypes

- **Shaman — Zee Shaman / Mug Shaman / Zee C'Thun Shaman (midrange, some combo):** Flexible minion–spell tempo built around **Mug'Zee** and **Al'Akir, Lord of Storms**; C'Thun variants add **C'Thun, Eye of the Empire** + **Gargantuan Slitherer** as a late-game finisher package.
- **Druid — C'Thun Druid (combo/ramp), Chef Druid (aggro–midrange tempo), Merithra Druid (ramp):** C'Thun Druid ramps into **C'Thun, Eye of the Empire**, **Fyrakk the Blazing**, **Ysera, Emerald Aspect**, and **Merithra of the Dream**. Chef Druid is a low-curve tempo deck restricted by **Chef Neth'rek**'s Start-of-Game condition (deck restricted to cheap minions).
- **Warrior — Yogg Warrior (control), Lo'Gosh Warrior (aggro), Pirate / Dragon Pirate Warrior (aggro), Khelos (Egg) Warrior:** Yogg Warrior controls the board with **Mastermind Yogg-Saron**, **Setesh**, **Captain Crowley**, and **Chainbreaker Hogger**. Lo'Gosh Warrior pressures early with **Lo'Gosh, Blood Fighter**. Pirate variants lean on weapons/pirates; Khelos Warrior on **The Egg of Khelos**.
- **Priest — Quest Priest (control/value), Thief Priest (midrange):** Quest completion and value generation; strong in slow matchups; more popular at lower ranks.
- **Demon Hunter — C'Thun DH / Void C'Thun DH (midrange–combo):** Early aggression carried into the late game by the C'Thun package (**Tentacle Lash**).
- **Warlock — XL Rafaamlock (combo/control, 40 cards), Zoolock (aggro), C'Thun Warlock (midrange):** Rafaamlock is a real meta archetype (~5–6% play) built around **Timethief Rafaam**'s 40-card Fabled+ rule; C'Thun Warlock uses **Ritual of C'Thun**.
- **Paladin — Pure Paladin / Holy Paladin (aggro–midrange):** Sticky boards and buffs; some lists use the **Commander Beatrix** sideboard mechanic.
- **Death Knight — Blood DK / Harold Blood DK (control), Unholy DK (aggro–midrange):** Blood rune builds aim to outlast aggressive decks; Rainbow DK performs poorly.
- **Rogue — Aya Rogue (midrange), Mill Rogue (control):** Aya Rogue is the most played Rogue deck (~8–9%), built around **Aya, Lotus Kingpin** and **Time Adm'ral Hooktail**.
- **Mage — Burn Mage (aggro/combo), Quest Mage (combo):** Face damage and spell synergies; mid-tier.
- **Hunter — Mech Hunter / N'Zoth Mech Hunter (aggro–midrange):** The only consistently competitive Hunter family in this window.

## Special deckbuilding mechanics in this meta (relevant to the validator)

- **Fabled cards** (`TIME_TRAVEL`): e.g. **Lo'Gosh, Blood Fighter**, **Muradin, High King**, **Gelbin of Tomorrow**. Normal cards in the deck list; no size/copy changes.
- **Sideboard cards**: **Commander Beatrix** (Paladin — deckstring carries a 10-card sideboard of a chosen 2-Cost minion) and **King of the Underbelly** (Hunter — 3 contraband Beasts). Main deck is still 30 cards.
- **Start-of-Game conditionals** (not hard legality errors, but strategy errors if broken): **Chef Neth'rek** (Druid), **Hamuul Runetotem** (Druid), **Mug'Zee** (Shaman), **Ysera, Emerald Aspect** (neutral).
- **Timethief Rafaam** (Warlock, Fabled+): deck size becomes **40** (10 Rafaams). XL Rafaamlock is a top-tier meta deck, but it was excluded from the dataset because it is a 40-card deck.
- **N'Zoth, Dream's End** (BE, 15 mana): neutral Old God finisher used across several classes.

**Dataset status (15 Dec 2026):** the 24 selected decks (`data/decks.json`) are all 30-card decks. Excluded on purpose: XL Rafaamlock (40-card), Thief Priest (20-card, Azalina Soulsever), N'Zoth Rogue (near-duplicate of Mill Rogue). Pure Paladin (D017) carries a Commander Beatrix sideboard (ignored in `cards`); six decks contain Fabled legendaries (their companion cards are in the deck code). All the cards above are Standard-legal (verified in the card DB: sets `TIME_TRAVEL`, `ESCAPEFROM_VIOLET_HOLD`, `BE`). Sideboard and Fabled handling to be confirmed with R2 and the tutor at tutorship #1.

## Sources

- [hsmonk.com/meta](https://hsmonk.com/meta) — Firestone tracker data, Standard, Diamond rank, last 20 days (~1.85M games), updated 2026-12-15: archetype tiers, class winrates, signature cards.
- [hs-manacost.ru/meta](https://hs-manacost.ru/meta/) — Diamond 4–Legend, 2026-12-14: winrate/popularity table.
- [hsreplay.net/decks](https://hsreplay.net/decks/) — deck pages labeled December 2026, patch 37.2 (e.g. Hunter/Mech Hunter).
- HSGuru and the HSReplay tier-list pages are not programmatically accessible (403/JS-heavy) from scripts; HSGuru remains the **primary manual source** for deck lists and stats when R1 collects the dataset (see `docs/data_sources.md`).

**Limitation (for the report):** all tracker statistics come from tracked players and a card's overall winrate does not guarantee it fits a given deck; rank-band and region slices differ. This belongs in the report's *Discussion & Threats* section.

---

## R4 Game Intro Notes (15-min talk for members who don't play the game)

1. **Mana curve:** Aggro decks want to win early with 1–3 mana cards; expensive cards clog the hand. Breaking the curve is the most common "obviously bad" substitution.
2. **Archetypes:** `aggro` (fast finish), `midrange` (tempo and efficient trades), `control` (defense, board clears, late game), `combo` (win with a specific card combination). These are ways to talk about decks; the dataset does not store archetype labels (team decision, 15 Dec 2026).
3. **Card advantage and synergy:** A card can look strong in isolation and still weaken a deck if it doesn't fit the deck's plan (tribe, spell school, condition, curve).
