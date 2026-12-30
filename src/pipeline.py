"""End-to-end LLM deck analysis pipeline for Project A4 (R3 — LLM Integration).

Flow per deck:
  deck -> render prompt (prompts/<strategy>.txt, never exposing `corruption`)
       -> LLM call (temperature=0, disk cache, retries)
       -> parse JSON (with 1 repair retry if malformed; count logged)
       -> validator (R2's src.validator.apply_changes, or stub if not merged yet)
       -> if illegal, feed errors back to LLM and retry (up to --max-attempts, default 3)
       -> save results/<run_id>/<deck_id>.json matching schemas/suggestion.schema.json

Usage:
  python -m src.pipeline --model gemini --prompt names_only --decks data/decks.json
  python -m src.pipeline --model gemini --prompt names_only --decks data/examples/decks_example.json --dry-run
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from src.llm_client import LLMClient

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"
RESULTS_DIR = ROOT / "results"
DEFAULT_CARDS_PATH = ROOT / "data" / "cards.json"
RAW_CARDS_PATH = ROOT / "data" / "raw" / "cards.collectible.json"
DEFAULT_CARD_STATS_PATH = ROOT / "data" / "card_stats.json"

MIN_CANDIDATE_INCLUSION_RATE = 0.05
EXCLUDED_DECK_SIZE_CARDS = frozenset({"Timethief Rafaam"})

_CACHED_DEFAULT_CARD_STATS: dict[str, Any] | None = None

HTML_TAG_RE = re.compile(r"<[^>]+>")


def clean_card_text(text: str | None) -> str:
    if not text:
        return ""
    cleaned = HTML_TAG_RE.sub("", text)
    cleaned = cleaned.replace("[x]", "").replace("$", "").replace("#", "")
    cleaned = " ".join(cleaned.split())
    return cleaned


def load_cards_db(cards_path: Path | None = None) -> list[dict[str, Any]]:
    """Load card database from data/cards.json (preferred) or fall back to raw HearthstoneJSON."""
    path = cards_path or DEFAULT_CARDS_PATH
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if RAW_CARDS_PATH.exists():
        return json.loads(RAW_CARDS_PATH.read_text(encoding="utf-8"))
    return []


def index_cards(cards: list[dict[str, Any]]) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_dbf: dict[int, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    for c in cards:
        dbf = c.get("dbfId") or c.get("dbf_id")
        if dbf is not None:
            by_dbf[int(dbf)] = c
        name = c.get("name")
        if isinstance(name, str) and name not in by_name:
            by_name[name] = c
    return by_dbf, by_name


def format_card_line(card_meta: dict[str, Any] | None, name: str, count: int | None = None) -> str:
    prefix = f"- {count}x {name}" if count is not None else f"- {name}"
    if not card_meta:
        return f"{prefix} | ? mana | - | UNKNOWN | UNKNOWN | (no card text available)"
    cost = card_meta.get("cost", "?")
    atk = card_meta.get("attack")
    hp = card_meta.get("health") or card_meta.get("durability")
    stats = f"{atk}/{hp}" if atk is not None and hp is not None else "-"
    ctype = card_meta.get("type", "UNKNOWN")
    rarity = card_meta.get("rarity", "UNKNOWN")
    text = clean_card_text(card_meta.get("text")) or "-"
    return f"{prefix} | {cost} mana | {stats} | {ctype} | {rarity} | {text}"


def load_card_stats(card_stats_path: Path | None = None) -> dict[str, Any]:
    """Load data/card_stats.json (for >=5% Prompt B candidate pool filtering)."""
    global _CACHED_DEFAULT_CARD_STATS
    if card_stats_path is None:
        if _CACHED_DEFAULT_CARD_STATS is not None:
            return _CACHED_DEFAULT_CARD_STATS
        if DEFAULT_CARD_STATS_PATH.exists():
            _CACHED_DEFAULT_CARD_STATS = json.loads(
                DEFAULT_CARD_STATS_PATH.read_text(encoding="utf-8")
            )
            return _CACHED_DEFAULT_CARD_STATS
        return {}
    if card_stats_path.exists():
        return json.loads(card_stats_path.read_text(encoding="utf-8"))
    return {}


def _eligible_dbfs_from_inclusion(
    hero_class: str,
    card_stats: dict[str, Any],
    min_inclusion_rate: float,
) -> set[int]:
    """Return dbf_ids meeting >=min_inclusion_rate in hero_class (or globally for NEUTRAL staples)."""
    entries = card_stats.get("cards")
    if not isinstance(entries, list) or not entries:
        return set()

    class_lists = (card_stats.get("inclusion") or {}).get("class_lists") or {}
    total_lists = sum(int(v) for v in class_lists.values()) if isinstance(class_lists, dict) else 0

    allowed: set[int] = set()
    for entry in entries:
        dbf = entry.get("dbf_id")
        if dbf is None:
            continue
        by_class = ((entry.get("inclusion") or {}).get("by_class")) or {}
        cls_inc = by_class.get(hero_class)
        if isinstance(cls_inc, dict):
            rate = max(float(cls_inc.get("rate", 0.0) or 0.0), float(cls_inc.get("rate_games", 0.0) or 0.0))
            if rate >= min_inclusion_rate:
                allowed.add(int(dbf))
                continue

        # Also keep NEUTRAL meta staples played in >=min_inclusion_rate of all meta lists globally
        # so low-sample classes (e.g. Hunter with only 4 lists) still see cross-class neutral tech.
        if str(entry.get("card_class", "")).upper() == "NEUTRAL" and total_lists > 0 and isinstance(by_class, dict):
            weighted = sum(
                float((v or {}).get("rate", 0.0) or 0.0) * int(class_lists.get(k, 0))
                for k, v in by_class.items()
                if isinstance(v, dict)
            )
            if (weighted / total_lists) >= min_inclusion_rate:
                allowed.add(int(dbf))
    return allowed


def build_candidate_pool(
    deck: dict[str, Any],
    cards: list[dict[str, Any]],
    max_neutral: int = 80,
    *,
    card_stats: dict[str, Any] | None = None,
    min_inclusion_rate: float = MIN_CANDIDATE_INCLUSION_RATE,
) -> list[dict[str, Any]]:
    """Return Standard-legal >=5% meta-played class & neutral cards for Prompt B.

    Excludes deck-size-altering cards (e.g. Timethief Rafaam). Uses R1's
    `inclusion.by_class` from data/card_stats.json so high-cost neutral staples
    are preserved instead of being truncated by mana cost. Falls back to all
    class cards + max_neutral neutrals only when card_stats is unavailable.
    """
    hero_class = str(deck.get("hero_class", "")).upper()
    stats_obj = load_card_stats() if card_stats is None else card_stats
    allowed_dbfs = (
        _eligible_dbfs_from_inclusion(hero_class, stats_obj, min_inclusion_rate)
        if min_inclusion_rate > 0 and stats_obj
        else set()
    )
    use_inclusion_filter = len(allowed_dbfs) > 0

    class_cards: list[dict[str, Any]] = []
    neutral_cards: list[dict[str, Any]] = []

    for c in cards:
        if c.get("name") in EXCLUDED_DECK_SIZE_CARDS:
            continue
        if "is_standard" in c and not c["is_standard"]:
            continue
        if c.get("type") == "HERO" and c.get("rarity") is None:
            continue

        dbf = c.get("dbfId") or c.get("dbf_id")
        if use_inclusion_filter and (dbf is None or int(dbf) not in allowed_dbfs):
            continue

        c_class = str(c.get("cardClass", "")).upper()
        c_classes = [str(x).upper() for x in (c.get("classes") or [])]
        if c_class == hero_class or hero_class in c_classes:
            class_cards.append(c)
        elif c_class == "NEUTRAL":
            neutral_cards.append(c)

    class_cards.sort(key=lambda x: (x.get("cost", 99), x.get("name", "")))
    neutral_cards.sort(key=lambda x: (x.get("cost", 99), x.get("name", "")))
    if use_inclusion_filter:
        return class_cards + neutral_cards
    return class_cards + neutral_cards[:max_neutral]


def format_matchups(deck: dict[str, Any]) -> str:
    """Format optional worst-matchup metadata for Prompt B (never reads `corruption`)."""
    raw = deck.get("worst_matchups") or deck.get("matchups")
    if not raw:
        return "- (No matchup data provided)"
    lines: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                opp = item.get("opponent") or item.get("archetype") or item.get("name") or "Unknown"
                wr = item.get("winrate")
                if isinstance(wr, (int, float)):
                    wr_str = f"{wr * 100:.1f}%" if wr <= 1.0 else f"{wr:.1f}%"
                    lines.append(f"- vs {opp}: {wr_str} winrate")
                else:
                    lines.append(f"- vs {opp}")
            elif isinstance(item, str) and item.strip():
                lines.append(f"- {item.strip()}")
    elif isinstance(raw, str) and raw.strip():
        lines.append(f"- {raw.strip()}")
    return "\n".join(lines) if lines else "- (No matchup data provided)"


def format_meta_context(deck: dict[str, Any]) -> str:
    """Build an optional meta & matchup context block for Prompt B."""
    parts: list[str] = []
    archetype = deck.get("archetype")
    if isinstance(archetype, str) and archetype.strip():
        parts.append(f"- Archetype: {archetype.strip()}")
    gameplan = deck.get("gameplan") or deck.get("mulligan_notes")
    if isinstance(gameplan, str) and gameplan.strip():
        parts.append(f"- Gameplan / Mulligan: {gameplan.strip()}")
    raw_matchups = deck.get("worst_matchups") or deck.get("matchups")
    if raw_matchups:
        parts.append("- Unfavorable matchups (prioritize improving these over already favorable matchups):")
        parts.append(format_matchups(deck))
    if not parts:
        return "- (No additional meta/matchup context provided.)"
    return "\n".join(parts)


def render_prompt(
    deck: dict[str, Any],
    prompt_strategy: str,
    cards: list[dict[str, Any]] | None = None,
    max_neutral_candidates: int = 80,
    *,
    card_stats: dict[str, Any] | None = None,
    min_inclusion_rate: float = MIN_CANDIDATE_INCLUSION_RATE,
) -> str:
    """Render prompt template for one deck. Never includes deck['corruption']."""
    template_path = PROMPTS_DIR / f"{prompt_strategy}.txt"
    if not template_path.exists():
        raise FileNotFoundError(f"Prompt template not found: {template_path}")
    template = template_path.read_text(encoding="utf-8")

    deck_cards = deck.get("cards", [])
    names_only_lines = [f"- {c['count']}x {c['name']}" for c in deck_cards]

    cards_list = cards or []
    by_dbf, by_name = index_cards(cards_list)

    deck_text_lines = []
    for c in deck_cards:
        meta = by_dbf.get(int(c["dbf_id"])) if "dbf_id" in c else None
        if meta is None:
            meta = by_name.get(c["name"])
        deck_text_lines.append(format_card_line(meta, c["name"], count=int(c["count"])))

    candidates = build_candidate_pool(
        deck,
        cards_list,
        max_neutral=max_neutral_candidates,
        card_stats=card_stats,
        min_inclusion_rate=min_inclusion_rate,
    )
    candidate_lines = [
        format_card_line(c, c["name"]) for c in candidates if isinstance(c.get("name"), str)
    ]
    if not candidate_lines:
        candidate_lines = ["- (No card database loaded; suggest Standard-legal cards by exact English name.)"]

    # Explicitly pass ONLY allowed deck metadata (never `corruption` or `stats`).
    return template.format(
        deck_name=deck.get("name", ""),
        hero_class=deck.get("hero_class", ""),
        format=deck.get("format", "STANDARD"),
        archetype=deck.get("archetype") or "N/A",
        gameplan=deck.get("gameplan") or deck.get("mulligan_notes") or "N/A",
        worst_matchups=format_matchups(deck),
        meta_context=format_meta_context(deck),
        deck_cards_names_only="\n".join(names_only_lines),
        deck_cards_with_text="\n".join(deck_text_lines),
        candidate_cards_with_text="\n".join(candidate_lines),
    )


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from LLM text, tolerating markdown fences or surrounding prose."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    # Fallback: locate the outermost JSON object braces
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        obj = json.loads(cleaned[start : end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError("Response does not contain a valid JSON object.")


def normalize_llm_payload(obj: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Validate and normalize the LLM's `analysis` and `changes` fields to match suggestion.schema.json."""
    if not isinstance(obj, dict):
        raise ValueError("Top-level JSON must be an object.")

    analysis_raw = obj.get("analysis")
    if not isinstance(analysis_raw, dict):
        raise ValueError("Missing or invalid 'analysis' object.")

    summary = analysis_raw.get("strategy_summary")
    synergies = analysis_raw.get("synergies")
    weaknesses = analysis_raw.get("weaknesses")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("'analysis.strategy_summary' must be a non-empty string.")
    if not isinstance(synergies, list) or not all(isinstance(s, str) for s in synergies):
        raise ValueError("'analysis.synergies' must be a list of strings.")
    if not isinstance(weaknesses, list) or not all(isinstance(w, str) for w in weaknesses):
        raise ValueError("'analysis.weaknesses' must be a list of strings.")

    changes_raw = obj.get("changes")
    if not isinstance(changes_raw, list):
        raise ValueError("Missing or invalid 'changes' list.")

    changes: list[dict[str, str]] = []
    for idx, ch in enumerate(changes_raw):
        if not isinstance(ch, dict):
            raise ValueError(f"changes[{idx}] must be an object.")
        rem = ch.get("remove")
        add = ch.get("add")
        reason = ch.get("reason")
        if not all(isinstance(v, str) and v.strip() for v in (rem, add, reason)):
            raise ValueError(f"changes[{idx}] must have non-empty string 'remove', 'add', and 'reason'.")
        changes.append({"remove": rem.strip(), "add": add.strip(), "reason": reason.strip()})

    analysis = {
        "strategy_summary": summary.strip(),
        "synergies": [s.strip() for s in synergies],
        "weaknesses": [w.strip() for w in weaknesses],
    }
    return analysis, changes


def stub_apply_changes(deck: dict[str, Any], changes: list[dict[str, str]]) -> dict[str, Any]:
    """Fallback validator used before R2's src/validator.py is merged.

    Checks max-3 changes and verifies removed cards exist in the deck.
    """
    errors: list[str] = []
    if len(changes) > 3:
        errors.append(f"Too many changes: {len(changes)} (maximum allowed is 3).")

    counts = Counter({c["name"]: int(c["count"]) for c in deck.get("cards", [])})
    for ch in changes:
        rem = ch["remove"]
        if counts[rem] <= 0:
            errors.append(f"Cannot remove '{rem}': card is not present in the deck (or not enough copies).")
        else:
            counts[rem] -= 1

    is_legal = len(errors) == 0
    return {
        "is_legal": is_legal,
        "errors": errors,
        "hallucinated_cards": [],
        "warnings": [],
        "final_deck_code": deck.get("deck_code") if is_legal else None,
    }


def load_validator_fn() -> tuple[Callable[[dict[str, Any], list[dict[str, str]]], Any], str]:
    """Import R2's src.validator.apply_changes if available, else return stub_apply_changes."""
    try:
        from src import validator as r2_validator  # type: ignore

        if hasattr(r2_validator, "apply_changes"):
            return r2_validator.apply_changes, "src.validator.apply_changes"
    except ImportError:
        pass
    return stub_apply_changes, "stub_apply_changes"


def invoke_validator(
    validator_fn: Callable[..., Any],
    deck: dict[str, Any],
    changes: list[dict[str, str]],
    *,
    strict_start_of_game: bool = False,
) -> tuple[dict[str, Any], str | None]:
    """Normalize validator output into (validation_dict, final_deck_code)."""
    if strict_start_of_game:
        try:
            res = validator_fn(deck, changes, strict_start_of_game=True)
        except TypeError:
            res = validator_fn(deck, changes)
    else:
        res = validator_fn(deck, changes)
    if isinstance(res, tuple) and len(res) == 2:
        val_raw, final_code = res
        val = {
            "is_legal": bool(val_raw.get("is_legal", False)),
            "errors": list(val_raw.get("errors", [])),
            "hallucinated_cards": list(val_raw.get("hallucinated_cards", [])),
            "warnings": list(val_raw.get("warnings", [])),
        }
        return val, final_code if val["is_legal"] else None

    if isinstance(res, dict):
        is_legal = bool(res.get("is_legal", False))
        val = {
            "is_legal": is_legal,
            "errors": list(res.get("errors", [])),
            "hallucinated_cards": list(res.get("hallucinated_cards", [])),
            "warnings": list(res.get("warnings", [])),
        }
        final_code = res.get("final_deck_code") if is_legal else None
        return val, final_code

    raise TypeError(f"Unexpected validator return type: {type(res).__name__}")


def process_deck(
    deck: dict[str, Any],
    *,
    client: LLMClient,
    prompt_strategy: str,
    run_id: str,
    cards: list[dict[str, Any]],
    validator_fn: Callable[..., Any],
    max_attempts: int = 3,
    max_neutral_candidates: int = 80,
    strict_start_of_game: bool = False,
    card_stats: dict[str, Any] | None = None,
    min_inclusion_rate: float = MIN_CANDIDATE_INCLUSION_RATE,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Run prompt -> LLM -> JSON parse -> validator feedback loop for a single deck."""
    prompt_text = render_prompt(
        deck,
        prompt_strategy,
        cards=cards,
        max_neutral_candidates=max_neutral_candidates,
        card_stats=card_stats,
        min_inclusion_rate=min_inclusion_rate,
    )
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": "You are a precise Hearthstone deckbuilding analyst. Always respond with valid JSON only.",
        },
        {"role": "user", "content": prompt_text},
    ]

    total_in = 0
    total_out = 0
    total_cost = 0.0
    malformed_json_count = 0
    returned_model = client.config.model

    analysis: dict[str, Any] = {
        "strategy_summary": "",
        "synergies": [],
        "weaknesses": [],
    }
    changes: list[dict[str, str]] = []
    validation: dict[str, Any] = {
        "is_legal": False,
        "errors": ["Pipeline did not complete."],
        "hallucinated_cards": [],
        "warnings": [],
    }
    first_attempt_validation: dict[str, Any] | None = None
    final_deck_code: str | None = None
    last_raw = ""
    attempts_used = 0

    for attempt in range(1, max_attempts + 1):
        attempts_used = attempt
        resp = client.chat(messages, json_mode=True)
        returned_model = resp.model
        total_in += resp.input_tokens
        total_out += resp.output_tokens
        total_cost += resp.cost_usd
        last_raw = resp.content

        # Parse JSON (if malformed, request a one-shot JSON repair within this attempt)
        parsed_ok = False
        parse_error = ""
        for repair_idx in range(2):
            try:
                obj = extract_json_object(last_raw)
                analysis, changes = normalize_llm_payload(obj)
                parsed_ok = True
                break
            except Exception as exc:
                parse_error = str(exc)
                malformed_json_count += 1
                if repair_idx == 0:
                    messages.append({"role": "assistant", "content": last_raw})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Your previous response was not valid JSON matching the required schema "
                                f"({parse_error}). Reply ONLY with a single valid JSON object containing "
                                f"'analysis' (strategy_summary, synergies, weaknesses) and 'changes' (0 to 3 items "
                                f"with remove, add, reason). No markdown fences or extra text."
                            ),
                        }
                    )
                    repair_resp = client.chat(messages, json_mode=True)
                    returned_model = repair_resp.model
                    total_in += repair_resp.input_tokens
                    total_out += repair_resp.output_tokens
                    total_cost += repair_resp.cost_usd
                    last_raw = repair_resp.content

        if not parsed_ok:
            validation = {
                "is_legal": False,
                "errors": [f"Malformed JSON output: {parse_error}"],
                "hallucinated_cards": [],
                "warnings": [],
            }
            if first_attempt_validation is None:
                first_attempt_validation = {
                    "is_legal": validation["is_legal"],
                    "errors": list(validation["errors"]),
                    "hallucinated_cards": list(validation["hallucinated_cards"]),
                    "warnings": list(validation["warnings"]),
                }
            final_deck_code = None
            if attempt < max_attempts:
                messages.append({"role": "assistant", "content": last_raw})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Please try again from scratch and output ONLY a valid JSON object matching the schema."
                        ),
                    }
                )
            continue

        # Validate changes via R2's validator (or stub)
        validation, final_deck_code = invoke_validator(
            validator_fn,
            deck,
            changes,
            strict_start_of_game=strict_start_of_game,
        )
        if first_attempt_validation is None:
            first_attempt_validation = {
                "is_legal": validation["is_legal"],
                "errors": list(validation["errors"]),
                "hallucinated_cards": list(validation["hallucinated_cards"]),
                "warnings": list(validation["warnings"]),
            }
        if validation["is_legal"]:
            break

        # Feed validator errors back to the model for correction
        if attempt < max_attempts:
            err_lines = "\n".join(f"- {e}" for e in validation["errors"])
            halluc_note = ""
            if validation["hallucinated_cards"]:
                halluc_note = (
                    "\nInvalid/non-existent card names: "
                    + ", ".join(validation["hallucinated_cards"])
                )
            messages.append({"role": "assistant", "content": last_raw})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Your suggested changes failed Hearthstone deck validation with the following error(s):\n"
                        f"{err_lines}{halluc_note}\n\n"
                        "Please fix ALL errors (max 3 changes, exact English Standard-legal card names, "
                        "removed cards must be in the deck, legal copy counts) and return the COMPLETE "
                        "corrected JSON object."
                    ),
                }
            )

    # Enforce schema maxItems=3 on saved output (if model violated it on the final attempt)
    saved_changes = changes[:3]
    if len(changes) > 3 and validation["is_legal"]:
        validation["is_legal"] = False
        validation["errors"].append(f"Model proposed {len(changes)} changes (max allowed is 3).")
        final_deck_code = None

    if first_attempt_validation is None:
        first_attempt_validation = {
            "is_legal": validation["is_legal"],
            "errors": list(validation["errors"]),
            "hallucinated_cards": list(validation["hallucinated_cards"]),
            "warnings": list(validation["warnings"]),
        }

    record = {
        "run_id": run_id,
        "deck_id": deck["deck_id"],
        "model": returned_model,
        "prompt_strategy": prompt_strategy,
        "analysis": analysis,
        "changes": saved_changes,
        "validation": validation,
        "first_attempt_validation": first_attempt_validation,
        "malformed_json_count": malformed_json_count,
        "attempts": attempts_used,
        "final_deck_code": final_deck_code,
        "usage": {
            "input_tokens": total_in,
            "output_tokens": total_out,
            "cost_usd": round(total_cost, 6),
        },
        "raw_response": last_raw,
    }
    stats = {"malformed_json_count": malformed_json_count}
    return record, stats


def default_run_id(
    model_alias: str,
    prompt_strategy: str,
    dry_run: bool,
    *,
    temperature: float = 0.0,
    repeat_index: int | None = None,
) -> str:
    today = dt.date.today().isoformat()
    parts = [model_alias, prompt_strategy]
    if temperature != 0.0 or repeat_index is not None:
        parts.append(f"t{temperature:g}".replace(".", "p"))
    parts.append(today)
    if repeat_index is not None:
        parts.append(f"rep{repeat_index}")
    if dry_run:
        parts.append("dryrun")
    return "__".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Project A4 LLM deckbuilding pipeline (R3).")
    parser.add_argument("--model", required=True, help="Model alias: 'gemini' or 'deepseek'")
    parser.add_argument(
        "--prompt",
        required=True,
        choices=["names_only", "card_text"],
        help="Prompt strategy name matching prompts/<strategy>.txt",
    )
    parser.add_argument("--decks", required=True, help="Path to decks JSON file (e.g. data/decks.json)")
    parser.add_argument("--cards", default=str(DEFAULT_CARDS_PATH), help="Path to cards.json")
    parser.add_argument("--card-stats", default=str(DEFAULT_CARD_STATS_PATH), help="Path to card_stats.json")
    parser.add_argument(
        "--min-inclusion-rate",
        type=float,
        default=MIN_CANDIDATE_INCLUSION_RATE,
        help="Minimum meta inclusion rate for Prompt B candidate pool (default: 0.05)",
    )
    parser.add_argument("--run-id", default=None, help="Custom run_id (folder under results/)")
    parser.add_argument("--max-attempts", type=int, default=3, help="Max validation feedback attempts (default: 3)")
    parser.add_argument("--temperature", type=float, default=0.0, help="Fixed sampling temperature (default: 0.0)")
    parser.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="Number of repeated runs for temperature/variability ablation (forces --no-cache when > 1)",
    )
    parser.add_argument("--limit", type=int, default=None, help="Process only the first N decks (for pilots/ablation)")
    parser.add_argument("--max-neutral-candidates", type=int, default=80, help="Max neutral cards in Prompt B pool")
    parser.add_argument(
        "--strict-start-of-game",
        action="store_true",
        help="Treat broken Start-of-Game conditions as validation errors fed back to the LLM",
    )
    parser.add_argument("--no-cache", action="store_true", help="Disable disk cache")
    parser.add_argument("--overwrite", action="store_true", help="Re-run decks that already have an output file")
    parser.add_argument("--dry-run", action="store_true", help="Use deterministic offline mock model (free)")
    args = parser.parse_args(argv)

    if args.repeats < 1:
        raise ValueError("--repeats must be >= 1")

    decks_path = Path(args.decks)
    if not decks_path.is_absolute():
        decks_path = ROOT / decks_path
    decks = json.loads(decks_path.read_text(encoding="utf-8"))
    if args.limit is not None:
        decks = decks[: args.limit]

    cards_path = Path(args.cards)
    if not cards_path.is_absolute():
        cards_path = ROOT / cards_path
    cards = load_cards_db(cards_path)

    card_stats_path = Path(args.card_stats)
    if not card_stats_path.is_absolute():
        card_stats_path = ROOT / card_stats_path
    card_stats = load_card_stats(card_stats_path)

    # Repeated ablation runs must bypass disk cache so each repeat samples freshly.
    use_cache = (not args.no_cache) and (args.repeats == 1)

    client = LLMClient(
        args.model,
        temperature=args.temperature,
        use_cache=use_cache,
        dry_run=args.dry_run,
    )
    validator_fn, validator_name = load_validator_fn()

    for rep in range(1, args.repeats + 1):
        rep_idx = rep if args.repeats > 1 else None
        if args.run_id:
            run_id = f"{args.run_id}__rep{rep}" if args.repeats > 1 else args.run_id
        else:
            run_id = default_run_id(
                client.config.alias,
                args.prompt,
                args.dry_run,
                temperature=args.temperature,
                repeat_index=rep_idx,
            )
        out_dir = RESULTS_DIR / run_id
        out_dir.mkdir(parents=True, exist_ok=True)

        print(
            f"Starting pipeline | run_id={run_id} | model={client.config.model} "
            f"| prompt={args.prompt} | temp={args.temperature} | decks={len(decks)} "
            f"| validator={validator_name} | cache={use_cache} | dry_run={args.dry_run}"
        )

        t_start = time.perf_counter()
        total_in = 0
        total_out = 0
        total_cost = 0.0
        total_malformed = 0
        legal_count = 0
        processed = 0

        for idx, deck in enumerate(decks, start=1):
            deck_id = deck["deck_id"]
            out_path = out_dir / f"{deck_id}.json"
            if out_path.exists() and not args.overwrite:
                print(f"  [{idx}/{len(decks)}] {deck_id}: SKIP (already exists)")
                continue

            record, deck_stats = process_deck(
                deck,
                client=client,
                prompt_strategy=args.prompt,
                run_id=run_id,
                cards=cards,
                validator_fn=validator_fn,
                max_attempts=args.max_attempts,
                max_neutral_candidates=args.max_neutral_candidates,
                strict_start_of_game=args.strict_start_of_game,
                card_stats=card_stats,
                min_inclusion_rate=args.min_inclusion_rate,
            )
            out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

            processed += 1
            total_in += record["usage"]["input_tokens"]
            total_out += record["usage"]["output_tokens"]
            total_cost += record["usage"]["cost_usd"]
            total_malformed += deck_stats["malformed_json_count"]
            if record["validation"]["is_legal"]:
                legal_count += 1

            status = "LEGAL" if record["validation"]["is_legal"] else "ILLEGAL"
            print(
                f"  [{idx}/{len(decks)}] {deck_id}: {status} | attempts={record['attempts']} "
                f"| tokens={record['usage']['input_tokens']}+{record['usage']['output_tokens']} "
                f"| cost=${record['usage']['cost_usd']:.4f}"
            )

        elapsed = time.perf_counter() - t_start
        summary_lines = [
            f"run_id: {run_id}",
            f"model: {client.config.model}",
            f"prompt_strategy: {args.prompt}",
            f"temperature: {args.temperature}",
            f"repeat: {rep}/{args.repeats}",
            f"strict_start_of_game: {args.strict_start_of_game}",
            f"validator: {validator_name}",
            f"cache_enabled: {use_cache}",
            f"dry_run: {args.dry_run}",
            f"decks_processed: {processed}/{len(decks)}",
            f"legal_decks: {legal_count}/{processed}",
            f"malformed_json_events: {total_malformed}",
            f"total_input_tokens: {total_in}",
            f"total_output_tokens: {total_out}",
            f"total_cost_usd: {total_cost:.6f}",
            f"elapsed_seconds: {elapsed:.2f}",
        ]
        # Note: saved as .log (NOT .json) so scripts/check_formats.py only scans suggestion JSONs.
        (out_dir / "run_summary.log").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
        print(f"Done in {elapsed:.2f}s | legal={legal_count}/{processed} | cost=${total_cost:.4f} | out={out_dir}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
