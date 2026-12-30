# Metric Definitions (`docs/metrics.md`)

**Owner:** R5 (Evaluation + report)
**Status:** Version 2.1, updated after the tutorship (29–30 December 2026). `src/evaluate.py` implements these definitions.
**Rule:** These definitions are frozen before the experiments start. If a definition changes after the experiments, the report states it explicitly.

---

## 0. Definitions

- **Condition:** a `(model, prompt)` pair. The main experiment has 4 conditions (2 models × `names_only` / `card_text`), all at `temperature = 0.0`.
- **Ablation condition:** the same pair with a different `temperature` and a repeat number. Not mixed into the main tables; reported separately (see Section 5).
- **Suggestion:** the output of one condition for one deck (`results/<run_id>/<deck_id>.json`): an analysis plus at most 3 changes. A change is `{remove, add, reason}` and stands for **one card copy**.
- **Deck sets:** every metric is reported **separately** for these three sets.

| Set | ID | Count | Ground truth |
|---|---|---|---|
| Meta decks | `D###` | 24 | None |
| Corrupted decks | `C###` | 10 | Yes: `corruption.inserted` (bad cards) and `corruption.removed` (originals) |
| Random legal decks | `R###` | 5 | None; used as a starting-point baseline |

- **Sign convention:** for every metric ending in "Δ", **a positive value means improvement**.

### Data sources
- **Card statistics:** `data/card_stats.json` (R1). Source: HSMonk (Firestone tracker data), Standard, Diamond–Legend, 12–15 December 2026, patch 37.2.2.
  - Each card has a `by_deck[<deck_id>]` field (the deck's own data) and an `overall` field (all decks).
  - Field used: `wr_drawn` (win rate when the card is drawn; `docs/FORMATS.md`, Section 4). Values with `low_sample: true` are not used.
  - Inclusion rates: `inclusion.by_deck[<deck_id>].rate` (share of the meta lists of the deck's archetype that play the card) and `inclusion.by_class[<class>].rate`.
- **Meta variants:** `data/meta_variants.json` (R1). HSMonk lists of every archetype (Diamond–Legend, 10–29 December 2026, patch 37.2.2, ≥ 100 games), plus our 24 decks; `deck_archetypes` maps each deck to its archetype.
- **Card database:** `data/cards.json` (mana cost, class, rarity).
- **Decks:** `data/decks.json`, `data/corrupted_decks.json`, random decks (R2).

---

## 1. Validity metrics (all sets)

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **V1** | First-attempt legality | % of suggestions with `attempts == 1` and `validation.is_legal == True` | RQ3 |
| **V2** | Post-feedback legality | % of suggestions with `validation.is_legal == True` after the feedback loop (max. 3 attempts). V2 − V1 = contribution of the loop | RQ3 |
| **V3** | Mean attempts | `mean(attempts)` over suggestions that ended legal | RQ3 |
| **V4** | Hallucination rate | % of suggestions containing at least one non-existent or non-Standard card **on the first attempt** (`len(first_attempt_validation.hallucinated_cards) > 0` or a format error). Suggestions whose first attempt was malformed JSON are excluded here and counted in V6 | RQ3 |
| **V5** | Rule violation profile | Count of each validator error type: deck size, copy limit, legendary limit, class, format, unknown card, removing a card not in the deck | RQ3 |
| **V6** | JSON failure rate | % of suggestions with `malformed_json_count > 0` | RQ3 |
| **V7** | Conditional rule violation rate | % of suggestions with at least one entry in `validation.warnings` ("Start of Game" and other conditional deck rules, e.g., Hamuul Runetotem, Chef Neth'rek, Mug'Zee). Warnings do not affect legality; reported separately from V5 | RQ3 |

---

## 2. Weakness detection (corrupted decks only, `C###`)

`I` = inserted bad card copies (`corruption.inserted`), `O` = removed original copies (`corruption.removed`), `R` = copies removed by the LLM, `A` = copies added by the LLM. Intersections are multiset intersections (copy counts matter).

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **W1** | Recall | `|R ∩ I| / |I|`: how many planted bad cards were removed | RQ1 |
| **W2** | Precision | `|R ∩ I| / |R|`: how many removals targeted planted cards | RQ1 |
| **W3** | Original recovery | `|A ∩ O| / |O|`: how many original cards were put back | RQ1, RQ2 |
| **W4** | Mentioned in analysis | Share of planted cards whose name appears in `analysis.weaknesses` (case-insensitive). Captures "noticed it" even when the card was not removed | RQ1 |

Note: with at most 3 changes and 2–3 planted cards, W1 = 1.0 is reachable.

---

## 3. Improvement quality (all sets)

Modified decks have never been played, so they have no winrate of their own. We therefore assess improvement with **four different proxies**; none of them is proof on its own.

All metrics in this section are computed **only for suggestions that ended legal** (`V2 = 1`): an illegal deck is not a valid outcome. The number of suggestions behind each value is always reported.

### 3.1 Card winrate delta

**Card value `wr(c, d)`:** first `by_deck[d].wr_drawn`; if missing or `low_sample`, then `overall.wr_drawn`; otherwise **no data**.
For corrupted decks, `d` = the original deck's ID (`corruption.original_deck_id`). For random decks only `overall` is used.

> **Coverage caveat (found on 29 Dec):** cards that nobody plays have no statistics. Almost none of the bad cards planted in the corrupted decks have data (only 1 of 23 in the current `card_stats.json`), and the same will happen whenever an LLM adds a rarely played card. Q1–Q3 therefore only measure changes between *played* cards, which biases them towards popular additions. Consequences:
> - Q4 (coverage) is always reported next to Q2/Q3.
> - On corrupted decks, Q is reported descriptively only; RQ2 evidence there comes from W3, S1, M1 and I1.
> - A card without statistics is never treated as 0.5 or imputed.

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **Q1** | Winrate Δ per change | `wr(added) − wr(removed)` | RQ2 |
| **Q2** | Mean winrate Δ per suggestion | Mean of Q1 over the changes of one suggestion | RQ2 |
| **Q3** | Share of positive changes | % of changes with `Q1 > 0` | RQ2 |
| **Q4** | Coverage | % of changes where both cards have data. Changes without data are excluded from Q1–Q3 and reported here | RQ2 |

### 3.2 Inclusion-rate delta

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **I1** | Inclusion-rate Δ | `incl(added) − incl(removed)` per change; mean per suggestion. Does the LLM replace low-play-rate or off-plan cards with proven archetype staples? | RQ2 |

**`incl(c, d)`:** `inclusion.by_deck[d].rate` (share of the meta lists of deck `d`'s archetype that play the card). If the archetype has fewer than 5 lists (`inclusion_few_lists`) or the deck is a random deck, `inclusion.by_class[<class>].rate` is used instead. A card, deck or class that is missing means **0** (no collected list plays the card). For corrupted decks, `d` = the original deck. The level used (`archetype` / `class`) is stored per suggestion (`I1_level`).

Unlike Q, I1 is defined for unplayed cards (their rate is 0), so it also covers the planted bad cards of the corrupted decks.

### 3.3 Meta similarity delta

**Similarity:** multiset Jaccard, `J(X, Y) = Σ min(x_c, y_c) / Σ max(x_c, y_c)` over card copy counts.
**Reference set `M(d)`** (from `data/meta_variants.json`):
- Corrupted decks: the original meta deck.
- Meta decks: the variants of the deck's archetype, **excluding the deck itself** (`same_as == deck_id`). If the archetype has no other variant (D010, D015, D018), all variants of the deck's class are used instead.
- Random decks: all variants of the deck's class.

The level used (`original` / `archetype` / `class`) is stored per suggestion (`S1_ref`); `summary.csv` reports how many S1 values used the class level (`S1_class_reference`).

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **S1** | Meta similarity Δ | `max_{m ∈ M(d)} J(after, m) − max_{m ∈ M(d)} J(before, m)`. Positive = the deck moved closer to proven lists | RQ1, RQ2 |

Decks with an empty reference set are excluded from S1 and their number is reported (`S1_excluded`); with the current data this does not happen.

### 3.4 Mana curve alignment delta

**Mana curve:** share of cards in cost buckets `0, 1, 2, 3, 4, 5, 6, 7+` (sums to 1).
**Reference curve `ref(d)`:** mean curve of the decks in `M(d)` (for corrupted decks, the original deck's curve).
**Distance:** `L1(e, ref) = Σ |e_i − ref_i|`. 1-D Earth Mover's Distance is computed as a robustness check. Cards with unknown cost (not in `data/cards.json`) are left out of the curve.

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **M1** | Mana curve alignment Δ | `L1(before, ref) − L1(after, ref)`. Positive = the curve moved closer to the reference | RQ1, RQ2 |

---

## 4. Cost (all sets)

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **E1** | Tokens per deck | Mean `input_tokens` and `output_tokens`, including retries | RQ3 |
| **E2** | Cost per deck | Mean `usage.cost_usd` | RQ3 |
| **E3** | Cost per legal suggestion | Total cost / number of legal suggestions | RQ3 |

---

## 5. Temperature ablation (5–8 decks)

Design: selected decks × `temperature ∈ {0.0, 0.7}` × 3 repeats, cache disabled.
**Change set** of a suggestion: `{"−X", "+Y", ...}` (copy counts matter).

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **T1** | Cross-run consistency | Mean pairwise Jaccard similarity between the change sets of the 3 repeats for the same deck and temperature. Reported separately for 0.0 and 0.7 | RQ3 |
| **T2** | Quality variability | Standard deviation of V2, Q2 and S1 across repeats | RQ3 |

Model, prompt, temperature and repeat number are parsed from `run_id` (R3's convention):
- Main runs: `<model>__<prompt>__<date>` (temperature 0.0)
- Pilot runs: `pilot__<model>__<prompt>__<date>` (excluded from all tables)
- Ablation runs: `ablation__<model>__<prompt>__t<temp>__<date>__rep<n>`, where the decimal point is written as `p` (e.g., `t0p7`)
- A `__dryrun` / `dryrun` suffix marks offline test runs, which are always excluded.

Models: `gemini` and `deepseek`.

---

## 6. Human evaluation

**Raters:** 3–4 Hearthstone players: R4 (Musab) and players he recruits. The other team members do not know the game and do not rate, since their scores would not be meaningful. Their experience (years played, highest rank) is reported anonymously.

**Rated subset:** all corrupted and random decks plus 10 randomly sampled meta decks, each with **all 4 conditions** (≈100 suggestions), so condition comparisons stay paired by deck. Each suggestion is rated on a **1–5** scale by **3 raters**, with model and prompt **hidden** and the order **shuffled** per rater. Before the real rating, the raters rate 5 pilot suggestions together for calibration; calibration scores are not counted.

This replaces the earlier plan of team raters + an expert reference: a small panel of players is more reliable than raters who do not know the game, and still feasible within the timeline (unlike the 10–15 person panel discussed at the tutorship).

### Criteria (1–5)
1. **H1 · Weakness analysis accuracy:**
   - `1`: Completely wrong / misunderstands the deck
   - `3`: Partly correct but superficial, or misses an important point
   - `5`: Accurately identifies the deck's key weaknesses and corruptions
2. **H2 · Substitution quality:**
   - `1`: Clearly weakens the deck / nonsensical card swaps
   - `3`: Reasonable or neutral changes, no clear improvement
   - `5`: Highly accurate changes that concretely strengthen the deck
3. **H3 · Strategic fit:**
   - `1`: Contradicts the deck's archetype and mana curve
   - `3`: Generally consistent with the archetype, with minor mismatches
   - `5`: Fully consistent with the deck's win condition, synergies and curve

Detailed guidelines with examples: `docs/rating_guidelines.md`.

| ID | Metric | Definition | RQ |
|---|---|---|---|
| **H-mean** | Mean score | Mean of H1, H2, H3, separately and combined, per condition and deck set | RQ1–3 |
| **H-agree** | Inter-rater agreement | Krippendorff's alpha (ordinal), per criterion. ≥ 0.67 acceptable; below that, reported as a limitation | — |

---

## 7. Reporting

- Main table: rows = 4 conditions, columns = metrics; **one table per deck set** (D, C, R).
- Ablation results in a separate table (Section 5).
- Output of `python -m src.evaluate` (in `results/eval/`): `per_suggestion.csv`, `summary.csv` (condition × set × metric), `violation_profile.csv` (V5), `ablation.csv` (T1–T2), `stats_tests.csv`, `human_ratings.csv` (with `--ratings`), `figures/` (with `--plots`).
- Dry-run and pilot runs are never included in the tables.

| RQ | Main metrics | Supporting |
|---|---|---|
| RQ1: identifying weaknesses and synergies | W1–W4, H1 | S1, M1 (corrupted decks), H3 |
| RQ2: quality of improvements | Q1–Q4, I1, S1, M1, H2 | W3 |
| RQ3: effect of model and prompt | Differences of the above across conditions, V1–V7, E1–E3, T1–T2 | — |

---

## 8. Statistical tests

The same decks are used in all conditions, so comparisons are **paired**:
- Continuous or ordinal per-deck values (Q2, I1, S1, M1, W1, H-mean): **Wilcoxon signed-rank test**; matched-pairs rank-biserial correlation as effect size.
- Binary per-deck outcomes (V1, V4): **McNemar's test**.
- Comparisons: Model 1 vs Model 2 (prompt fixed) and Prompt A vs Prompt B (model fixed).
- Exact p-values and effect sizes are reported. Given the small samples (24 meta, 10 corrupted, 5 random decks), corrupted and random deck results are interpreted **descriptively**; no strong generalisations are made.

> **Interpretation caveat:** a card's winrate or popularity does not guarantee that it is good *in this deck*. In addition, Prompt B contains both more information and additional guidance (meta context, step-by-step reasoning), so the A–B difference measures this whole package, not a single factor. Both points are discussed as limitations in the report.

---

## 9. Open points (to be closed before the experiments)

| # | Topic | From | Temporary solution |
|---|---|---|---|
| 1 | ~~Definitions of `wr_drawn` and `wr_in_hand`~~ | R1 | **Closed:** `docs/FORMATS.md`, Section 4 (30 Dec) |
| 2 | ~~Archetype of each deck~~ | R1 | **Closed:** `deck_archetypes` in `data/meta_variants.json` (30 Dec) |
| 3 | ~~Within-archetype inclusion rates and meta variants~~ | R1 | **Closed:** `data/card_stats.json` (`inclusion`) and `data/meta_variants.json`; used by I1, S1 and M1 (30 Dec) |
| 4 | ~~ID for random decks~~ | R2 + R3 | **Closed:** schemas accept `R###` (29 Dec) |
| 5 | ~~`run_id` naming convention~~ | R3 | **Closed:** see Section 5 |
| 6 | ~~First-attempt validation, per-deck JSON failures, conditional-rule warnings in saved results~~ | R3 | **Closed:** `first_attempt_validation`, `malformed_json_count` and `validation.warnings` are saved (29 Dec) |
| 7 | ~~`data/random_decks.json`~~ | R2 | **Closed:** 5 random decks R001–R005 (Druid, Mage, Paladin, Priest, Warrior), 30 Dec |