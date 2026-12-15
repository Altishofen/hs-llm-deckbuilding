# LLM-based Deckbuilding and Strategic Analysis in Hearthstone

LLM for Software Engineering, a.y. 2026-2027, Project A4.

We evaluate whether LLMs can identify strategic weaknesses in competitive Hearthstone (Standard) decks and suggest card substitutions that are legal and effective. We compare 2 LLMs × 2 prompting strategies.

## Research questions
1. **RQ1:** How accurately can LLMs identify strategic weaknesses and synergies in existing decks?
2. **RQ2:** How effective are LLM-generated deck improvements compared to existing competitive deck configurations?
3. **RQ3:** How do different LLMs and prompting strategies influence the quality of the recommendations?

## Repository structure
```
data/
  cards.json              # card database (from HearthstoneJSON), owned by role 1
  decks.json              # competitive meta decks, owned by role 1
  corrupted_decks.json    # decks with known bad cards inserted, owned by the game expert
  examples/               # format examples (read these first)
schemas/                  # JSON Schemas: the shared contract between roles
prompts/                  # frozen prompt templates, owned by role 4
src/
  validator.py            # deck legality checks, owned by role 2
  pipeline.py             # LLM calls + feedback loop, owned by role 3
  evaluate.py             # metrics, owned by role 5
results/                  # raw LLM outputs (never edited by hand)
report/                   # Overleaf technical report (max 6 pages)
docs/
  FORMATS.md              # explanation of the data formats
```

## Setup
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # then put your API keys in .env
python scripts/check_formats.py   # checks all JSON files against the schemas
```

## Tests
```bash
python -m unittest discover -s tests   # all unit tests
```
GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request to `main`: format
checks (`scripts/check_formats.py`), the unittest suite, a rebuild of `data/cards.json`,
`data/decks.json` and `data/corrupted_decks.json` (the result must equal the committed files), and
a check that no `.env` or API key is tracked.

## Team and roles
| Role | Member | Responsibility |
|---|---|---|
| 1. Data | Zeynep | Card DB, meta decks + winrates |
| 2. Validator & tools | Gürkan | Deck code encode/decode, legality checks |
| 3. LLM integration | Eren | API calls, pipeline, logging |
| 4. Prompts + game expert | Musab | Prompt strategies, corrupted decks |
| 5. Evaluation & report | Tan | Metrics, human rating form, plots, report |

Everyone takes part in the blind human rating.

## Working rules
- Work on your own branch and merge into `main` through a pull request. Someone else reviews each PR.
- Never commit `.env` or API keys.
- Data files must pass `python scripts/check_formats.py` before they are merged.
- Once experiments start, prompts in `prompts/` are frozen. Do not edit them; if one must change, re-run all experiments.
- Files in `results/` are written only by the pipeline.
