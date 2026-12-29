# Post-Tutorship Plan Updates (`docs/plan_updates_post_tutorship_TO_REVIEW.md`)

**Date:** 2026-12-22  
**Status:** Draft for team review — *This is a post-tutorship updated approach prepared from the summary of our tutoring meeting. We can review this together and then decide on the possible solutions more clearly.*

---

## 1. Key Scope Decisions (Post-Tutorship)

1. **Patch Isolation & Exclusion of Niche / Deck-Size-Altering Cards:**
   - Freeze all data to **Patch 37.2.2** (`Build 260263`).
   - **Exclude** cards that alter the 30-card deck size rule (e.g., `Timethief Rafaam` 40-card Warlock) and ultra-niche cards (<5% play rate in meta decks) from the dataset and Prompt B candidate pool. Justify this explicitly in the report's *Dataset* section.
2. **Richer Prompt B Context (Meta & Matchup Positioning):**
   - Upgrade Prompt B (`card_text`) to include:
     - Structured deck metadata: **archetype** (`aggro`/`midrange`/`control`/`combo`) + 1–2 line gameplan/mulligan summary.
     - **Meta & matchup context:** Top competing meta archetypes and the deck's **2–3 most unfavorable matchups**, instructing the LLM to prioritize improving bad matchups rather than over-optimizing already favorable ones.
     - Structured step-by-step reasoning (lightweight CoT inside `analysis` before proposing `changes`) + optional 1-shot formatting example.
3. **Validator Conditional Rules ("Start of Game"):**
   - Extend `src/validator.py` to check known **Start of Game / conditional deck triggers** (e.g., `Hamuul Runetotem`, `Chef Neth'rek`, `Mug'Zee`) and report violations as structured warnings/errors fed back to the LLM.
4. **Small Ablations (No Run Explosion):**
   - **Temperature & Output Variability Ablation (R3 + R5):** Keep `temperature = 0.0` for the main ~160 runs, plus run a small ablation on **5–8 decks × `temperature ∈ {0.0, 0.7}` × 3 repeats** (~30–48 extra calls, <\$0.50) to measure consistency and hyperparameter sensitivity.
   - **Randomized Legal Deck Baseline (R2 + R4 + R3):** Add **5 randomly generated Standard-legal 30-card decks** alongside the 8–10 corrupted meta decks to compare LLM optimization from a random legal starting point vs. real meta decks.
5. **Passive Automated Evaluation Instead of External Expert Panel:**
   - Recruiting 10–15 external Hearthstone experts to blind-score 160 runs is not feasible within the winter timeline. Instead, we strengthen our **automated, passive meta-alignment metrics** (below) and combine them with our **internal calibrated blind rating + R4 (Musab) as the domain-expert reference**.
6. **Simulator Feasibility (Time-Boxed Check):**
   - Existing open-source Hearthstone simulators generally do not support Patch 37.2.2 cards/mechanics. R2/R4 will perform a **max 2-hour check**; if no up-to-date simulator exists, we document this clearly in *Methodology / Threats to Validity* as the rationale for our automated meta-alignment + corrupted-deck + expert-reference evaluation triad.
7. **Administration & Communication:**
   - **1 tutorship session remains** — reserve it for final pre-submission review in Week 6.
   - Direct game-specific technical questions to **Tommaso** via email, keeping the whole team in CC.

---

## 2. Passive Automated Evaluation Suite (Replacing External Panel)

All of these metrics run automatically in `src/evaluate.py` (R5) using R1's collected meta data — **zero external raters required**:

| Metric | How It Works (Passive / Automated) | What It Measures | RQ |
|---|---|---|---|
| **Meta Lookalike Similarity (Nearest-Neighbor Δ)** | Compute Jaccard / card-overlap similarity between the modified 30-card deck and the pool of **top-performing real meta variants** of the same class/archetype (before vs. after LLM changes). | Does the LLM move the deck *closer* to proven high-winrate meta lists (especially on corrupted & randomized decks)? | RQ1, RQ2 |
| **Archetype Inclusion-Rate Δ** | Mean meta inclusion rate (within class/archetype) of `added` cards minus `removed` cards. | Does the LLM replace low-play-rate/off-plan cards with proven archetype staples? | RQ2 |
| **Card Winrate Δ** *(existing)* | Mean card winrate (`played`/`drawn` WR) of `added` cards minus `removed` cards. | Proxy for statistical strength improvement. | RQ2 |
| **Mana Curve Alignment Δ** | L1 / Earth Mover's Distance between the deck's mana curve and the mean mana curve of top meta decks of the same archetype (before vs. after). | Does the LLM preserve or repair the archetype's mana curve? | RQ1, RQ2 |
| **Corrupted-Deck Recovery** *(existing)* | Recall/precision of removing injected bad cards + rate of restoring original cards. | Ground-truth weakness detection. | RQ1 |
| **Legality, Hallucination & Retry Cost** *(existing)* | 1st-attempt legality, post-feedback legality, hallucination rate, conditional-rule violations, attempts, tokens, USD cost. | Reliability & efficiency across models/prompts. | RQ3 |
| **Multi-Run Variability** *(new ablation)* | Agreement / Jaccard overlap of suggested `changes` across 3 repeated runs at `temp=0.0` vs `temp=0.7`. | Output stability & temperature sensitivity. | RQ3 |
| **Internal Rating + R4 Expert Reference** | Calibrated blind team rating (with **Musab / R4** as domain-expert reference + Krippendorff's alpha). | Qualitative strategic sanity check. | RQ1–3 |

---

## 3. Updated Action Items by Role

### R1 · Zeynep (Data)
- [ ] Apply the approved filter: **30-card decks only** (exclude `Timethief Rafaam` / deck-size-altering decks) and exclude <5% play-rate cards from the candidate pool (`data/cards.json`); document the justification in `docs/data_collection.md`.
- [ ] For each collected meta deck (or archetype), also record:
  - **2–3 worst matchups** (opponent archetype + winrate) for Prompt B's meta context.
  - **Multiple top meta variants** (or archetype card inclusion rates) so R5 can compute **Meta Lookalike Similarity** and **Inclusion-Rate Δ**.
- [ ] Ensure `data/card_stats.json` includes both card winrate and class/archetype **inclusion rate** where freely available on HSGuru/HSReplay.

### R2 · Gürkan (Validator & Tools)
- [ ] Keep all decks strictly **30 cards** in `src/validator.py` (no 40-card exception needed).
- [ ] Add **conditional / Start-of-Game rule checks** (e.g., `Hamuul Runetotem`, `Chef Neth'rek`, `Mug'Zee`) returning readable violation messages.
- [ ] Add a small script (`scripts/make_random_decks.py`) to generate **5 valid randomized Standard-legal 30-card decks** for the random baseline.
- [ ] Time-boxed (≤2h) check with R4 on whether any open-source HS simulator supports Patch 37.2.2; record the one-paragraph finding for the report.

### R3 · Eren (LLM Integration)
- [ ] Update `src/pipeline.py` to pass the new optional **meta & matchup context** fields into Prompt B (`card_text.txt`) without leaking `corruption`.
- [ ] Add CLI support (or wrapper script) for the **temperature & multi-run variability ablation** (e.g., `--temperature 0.7 --repeats 3 --limit 6` using distinct `run_id`s and `--no-cache` for repeats).
- [ ] Run the 3-deck pilot with R4 as soon as `data/cards.json`, `data/decks.json`, and `src/validator.py` are merged.

### R4 · Musab (Prompts & Game Expert)
- [ ] Update `prompts/card_text.txt` (Prompt B) to include the deck's **archetype + brief gameplan** and **unfavorable matchups** section, plus explicit step-by-step reasoning guidance (CoT) before outputting `changes`.
- [ ] Review the 5 randomized legal baseline decks (from R2) alongside the 8–10 corrupted meta decks.
- [ ] Serve as the **domain-expert reference** during Stage 4 blind evaluation (scoring outputs blindly alongside the team calibration).

### R5 · Tan (Evaluation & Report)
- [ ] Add the **passive automated metrics** to `src/evaluate.py`:
  1. Meta Lookalike Similarity Δ (Jaccard overlap vs. top meta variants of same class/archetype)
  2. Archetype Inclusion-Rate Δ
  3. Mana Curve Alignment Δ
  4. Multi-run Variability (for the temperature ablation)
- [ ] Add a short justification in *Methodology / Threats to Validity* explaining: (a) exclusion of deck-size-altering & <5% play-rate cards, (b) why existing open-source simulators cannot evaluate Patch 37.2.2, and (c) how automated meta-alignment + corrupted/random baselines + R4 expert reference address the lack of a 10–15 external expert panel.
- [ ] Coordinate the final remaining tutorship session for Week 6 pre-submission review; CC the whole team on any emails to Tommaso.
