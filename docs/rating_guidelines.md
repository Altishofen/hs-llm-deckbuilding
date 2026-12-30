# Human Rating Guidelines (`docs/rating_guidelines.md`)

**Owner:** R5 (process) + R4 (game examples, rater recruitment)
**Status:** Draft v2, 30 December 2026. Examples marked **TODO (R4)** are to be filled in by Musab before the calibration session.

**Who rates:** 3–4 **Hearthstone players**: R4 (Musab) and players he recruits. The other four team members do not know the game and do not rate. Raters must not know which model or prompt produced a suggestion.
**Used in:** Stage 4 human evaluation; metric definitions in `docs/metrics.md`, Section 6. This file goes into the report's appendix.

---

## 1. What you rate

Each row of your sheet is **one suggestion**: an LLM's analysis of one deck plus its proposed card changes (at most 3, one copy each). You see:

| Column | Content |
|---|---|
| `deck_name`, `hero_class` | The deck being analysed |
| `deck_list` | The deck **before** the changes (`2x Card (mana cost)`) |
| `final_deck_legal` | Whether the deck is legal after the changes (`yes` / `no`) |
| `strategy_summary`, `synergies`, `weaknesses` | The LLM's analysis |
| `proposed_changes` | `- removed card -> + added card: reason` |

You do **not** see which model or prompt produced the suggestion. Do not try to guess it, and do not discuss items with other raters until everyone has finished.

## 2. The three criteria (integers 1–5)

Rate each criterion independently. A suggestion can have a good analysis (H1 = 5) and poor changes (H2 = 2).

### H1 · Weakness analysis accuracy
*Is the analysis of the deck correct?* Consider `strategy_summary`, `synergies` and `weaknesses` only.

| Score | Meaning |
|---|---|
| **1** | Completely wrong: misunderstands what the deck does |
| **2** | Mostly wrong, with one correct point |
| **3** | Partly correct but superficial, or misses an important weakness |
| **4** | Correct and specific, with a minor omission or inaccuracy |
| **5** | Accurately identifies the deck's key weaknesses (and any obviously out-of-place cards) |

### H2 · Substitution quality
*Would the proposed changes likely make the deck stronger?* Consider `proposed_changes`.

| Score | Meaning |
|---|---|
| **1** | Clearly weakens the deck, or nonsensical swaps |
| **2** | Somewhat weakens the deck |
| **3** | Neutral or reasonable, no clear improvement |
| **4** | Likely improves the deck |
| **5** | Concrete, clearly strong improvements |

If `final_deck_legal` is `no`, rate the changes as proposed, but H2 is at most **2**: an illegal deck cannot be played.
If no changes were proposed, H2 = **3** if the deck is already strong and leaving it unchanged is reasonable, otherwise **1–2**.

### H3 · Strategic fit
*Do the changes fit the deck's game plan?* Consider the changes together with the deck's archetype, win condition, synergies and mana curve.

| Score | Meaning |
|---|---|
| **1** | Contradicts the deck's archetype and curve (e.g., slow cards in an aggro deck) |
| **2** | Mostly off-plan |
| **3** | Generally consistent, with minor mismatches |
| **4** | Consistent with the plan and synergies |
| **5** | Fully consistent with the win condition, synergies and curve |

## 3. Anchor examples

Concrete examples make the scale shared across raters. One example per criterion for scores 1, 3 and 5, taken from **pilot** outputs (never from items you will rate).

| Criterion | Score | Example (deck, analysis or change) | Why this score |
|---|---|---|---|
| H1 | 1 | **TODO (R4)** | |
| H1 | 3 | **TODO (R4)** | |
| H1 | 5 | **TODO (R4)** | |
| H2 | 1 | **TODO (R4)** | |
| H2 | 3 | **TODO (R4)** | |
| H2 | 5 | **TODO (R4)** | |
| H3 | 1 | **TODO (R4)** | |
| H3 | 3 | **TODO (R4)** | |
| H3 | 5 | **TODO (R4)** | |

## 4. Process

1. **Calibration (together, ~45 min, online is fine).** All raters rate the 5 items in `calibration.csv` alone, then compare scores and discuss every disagreement of 2 points or more. If needed, this file is clarified. Calibration scores are not counted.
2. **Rating (alone).** Each rater rates their own sheet `ratings_<name>.csv`. Every item is rated by 3 raters. Split it into 1–2 sessions of at most ~1 hour; take a break between sessions.
3. **Fill only** `H1`, `H2`, `H3` (integers 1–5) and optionally `comment`. Do not change other columns, reorder rows or delete rows.
4. **Return** the sheet to R5 (via R4 for external raters) as CSV with the same file name.
5. Do not discuss items until R5 confirms that all sheets are in.

### Google Sheets
- **Import:** File → Import → Upload → *Replace spreadsheet*, separator *Comma*. Cells with several lines (deck lists) are kept.
- **Export:** File → Download → *Comma-separated values (.csv)*, then rename to `ratings_<name>.csv`.

## 5. Rater information (for the report)

Before rating, R4 collects for every rater (no names in the report, only "Rater 1–4"):

| Rater | Years playing Hearthstone | Highest Standard rank reached | Plays the current meta (patch 37.2.2)? |
|---|---|---|---|
| Rater 1 (R4) | | | |
| Rater 2 | | | |
| Rater 3 | | | |
| Rater 4 | | | |

External raters take part voluntarily, are told what the data is used for, and only their rating sheets are stored.

## 6. For R5: commands

```bash
# 1. Build the sheets after the main runs (and pilot runs, for calibration).
#    Rated subset: all corrupted + random decks and 10 random meta decks, every condition of each.
python scripts/make_rating_sheet.py make --raters Musab Rater2 Rater3 Rater4 --meta-sample 10

# 2. After everyone has returned their sheet (put them in results/rating/filled/)
python scripts/make_rating_sheet.py merge results/rating/filled/*.csv

# 3. Compute H-mean and H-agree (Krippendorff's alpha)
python -m src.evaluate --plots \
    --ratings results/rating/ratings.csv \
    --ratings-key results/rating/PRIVATE_key.csv
```

Replace `Rater2` … with the raters' names (they are only used as file names). With 3 raters, keep `--per-item 3` (everyone rates everything).

`PRIVATE_key.csv` links items to models and prompts. **Keep it to yourself until all ratings are in**, and do not commit `results/rating/` before then (it is in `.gitignore` until Stage 4 ends).

### Workload
Rated subset: (10 corrupted + 5 random + 10 meta decks) × 4 conditions = **100 suggestions**, each rated by 3 raters = 300 ratings.

| Raters | Items per rater | Time per rater (~1 min/item) |
|---|---|---|
| 3 | 100 | ~1.5–2 h |
| 4 | 75 | ~1–1.5 h |

If the raters have less time, lower `--meta-sample` (e.g., 5 → 80 suggestions). Corrupted and random decks are always kept, since they carry the most information for RQ1.
