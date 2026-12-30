# Open-Source Hearthstone Simulator Feasibility Check (`docs/simulator_check.md`)

**Owners:** R2 (Gürkan) & R4 (Musab)  
**Date:** 2026-12-30  
**Purpose:** Time-boxed (≤2h) check on whether any open-source Hearthstone simulator supports **Patch 37.2.2 (Build 260263)** Standard decks for automated winrate evaluation, providing concrete rationale for *Methodology* and *Threats to Validity* (R5).

---

## 1. Summary Finding

**No existing open-source Hearthstone simulator can reliably simulate our Patch 37.2.2 (Build 260263) Standard decks or evaluate 1–3 card substitutions.**

Even the most actively maintained fork (`SabOrg228/SabberStone-Modern`, updated Dec 2026) targets an older card snapshot (**Patch 37.0.0 / Build 255130**), has incomplete card-effect coverage, rejects several Standard sideboard mechanics used in our dataset, and relies on simple heuristic/random bots that cannot play complex meta archetypes accurately enough to resolve small card-level winrate deltas.

---

## 2. Candidate Simulators Checked

| Project | Language | Last Activity (checked 2026-12-30) | Card / Patch Coverage | Blockers for Project A4 (Patch 37.2.2 Standard) |
|---|---|---|---|---|
| **`SabOrg228/SabberStone-Modern`** | C# (.NET 9) | Active (`2026-12-29`) | Pinned to **Patch 37.0.0 (Build 255130)** | 1. **Patch mismatch:** `BE_EVENT_106` (*Arcane Seal*) in our decks does not exist in Build 255130, and **9 cards** in our dataset changed mana cost / attack / health between 37.0.0 and 37.2.2 (*Mastermind Yogg-Saron* `9→10`, *Y'Shaarj, Titan Bane* `10→9`, *Setesh* `7→6`, *Decimation* `6→5`, *Time Adm'ral Hooktail* `5→6`, *Tinker* `2→1`, *Grafted Knight* `3/3→3/4`, *Flamespitter* `3/2 vs 3/3`, *Tricksy Improviser* `4/4→4/3`).<br>2. **Partial effect coverage:** Its README notes *"Support for individual card effects varies"*.<br>3. **Rejected mechanics:** Its `Lab` runner targets **Wild** and explicitly rejects `Commander Beatrix` (`D017`), `King of the Underbelly`, and non-E.T.C. sideboard owners.<br>4. **Bot noise:** Policies (`random`, `basic-aggro`, `silverfish`) cannot pilot intricate 37.2.2 synergies (*C'Thun*, *Quest Priest*, *Mill Rogue*) at human/meta skill, drowning small 1–3 card winrate differences in simulation noise. |
| **`jleclanche/fireplace`** | Python 3 | `2026-12-29` | **Patch 25.6.2 (Build 170126, 2023)** | Missing all 2025–2026 Standard expansions (*Into the Emerald Dream*, *The Lost City of Un'Goro*, *Across the Timeways*, *Cataclysm*, *Escape from Violet Hold*, *Reign of the Black Empire*). |
| **`hiddenswitch/Spellsource`** | Java | Active (`2026-12-30`) | Standalone custom CCG engine | Diverged from official Hearthstone; does not track Blizzard Patch 37.2.2 Standard cards. |
| **`demilich1/metastone`** | Java | `2018-08-17` | Frozen in 2018 | Legacy/unmaintained. |
| **`MCG-NJU/AutoTavern` (`TavernGym`)** | Python / Rust | 2026 | *Hearthstone Battlegrounds* only | Simulates Battlegrounds auto-battler mode, not Constructed Standard. |

---

## 3. Ready-to-Use Paragraph for the Report (R5 · *Methodology / Threats to Validity*)

> **Absence of an up-to-date game simulator.** Evaluating 1–3 card substitutions directly through simulated matches requires an engine that faithfully implements all Patch 37.2.2 (Build 260263) Standard card effects as well as competitive-level piloting agents. We audited existing open-source Hearthstone simulators—including `fireplace` (currently updated up to Patch 25.6.2), `MetaStone` (unmaintained since 2018), `Spellsource` (a diverged custom card-game engine), `AutoTavern` (restricted to Battlegrounds), and `SabberStone-Modern` (actively maintained C# rules engine, but pinned to Patch 37.0.0 Build 255130). In `SabberStone-Modern`, one card from our dataset (*Arcane Seal*, `BE_EVENT_106`) is absent, nine dataset cards have outdated stats/costs relative to Patch 37.2.2, individual card-effect coverage is incomplete, and its match runner rejects certain Standard sideboard mechanics (e.g., *Commander Beatrix*). Furthermore, simple heuristic/random bots cannot reliably pilot synergy-heavy archetypes such as *C'Thun* or *Quest* decks, making small winrate differences unmeasurable via simulation. Consequently, we evaluate substitution quality through a multi-signal passive and human triad: (1) ground-truth recovery on corrupted meta decks and randomized legal baselines, (2) empirical HSMonk card winrate, archetype inclusion-rate, and meta-similarity/mana-curve alignment metrics, and (3) calibrated blind team ratings alongside an expert reference (R4).
