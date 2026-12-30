"""Stage 3 batch experiment & ablation runner for Project A4 (R3 — Plan v3).

Runs the 2 models x 2 prompts matrix across meta, corrupted, and (if present)
random baseline decks, plus the optional temperature/variability ablation.
Validates all outputs with scripts/check_formats.py after completion.

Usage:
  python scripts/run_experiments.py --mode pilot --dry-run
  python scripts/run_experiments.py --mode main
  python scripts/run_experiments.py --mode ablation --ablation-limit 6 --ablation-repeats 3
  python scripts/run_experiments.py --mode all --strict-start-of-game
"""
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.pipeline import main as pipeline_main

DEFAULT_DECK_FILES = [
    ROOT / "data" / "decks.json",
    ROOT / "data" / "corrupted_decks.json",
    ROOT / "data" / "random_decks.json",
]


def existing_deck_files(paths: list[Path]) -> list[Path]:
    return [p for p in paths if p.exists()]


def run_check_formats() -> int:
    print("\n=== Running scripts/check_formats.py ===")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_formats.py")],
        cwd=str(ROOT),
        check=False,
    )
    return proc.returncode


def run_combo(
    *,
    model: str,
    prompt: str,
    deck_files: list[Path],
    run_id: str,
    temperature: float,
    repeats: int,
    limit: int | None,
    strict_start_of_game: bool,
    overwrite: bool,
    dry_run: bool,
) -> int:
    for deck_file in deck_files:
        argv = [
            "--model",
            model,
            "--prompt",
            prompt,
            "--decks",
            str(deck_file),
            "--run-id",
            run_id,
            "--temperature",
            str(temperature),
            "--repeats",
            str(repeats),
        ]
        if limit is not None:
            argv += ["--limit", str(limit)]
        if strict_start_of_game:
            argv.append("--strict-start-of-game")
        if overwrite:
            argv.append("--overwrite")
        if dry_run:
            argv.append("--dry-run")

        print(f"\n>>> pipeline {' '.join(argv)}")
        rc = pipeline_main(argv)
        if rc != 0:
            return rc
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Batch runner for Project A4 experiments & ablation (R3).")
    parser.add_argument(
        "--mode",
        choices=["pilot", "main", "ablation", "all"],
        default="pilot",
        help="Experiment suite to run (default: pilot)",
    )
    parser.add_argument("--models", nargs="+", default=["gemini", "deepseek"], help="Model aliases to run")
    parser.add_argument(
        "--prompts",
        nargs="+",
        default=["names_only", "card_text"],
        choices=["names_only", "card_text"],
        help="Prompt strategies to run",
    )
    parser.add_argument("--date-tag", default=dt.date.today().isoformat(), help="Date tag for run_id folders")
    parser.add_argument("--pilot-limit", type=int, default=3, help="Number of decks for pilot mode (default: 3)")
    parser.add_argument("--ablation-limit", type=int, default=6, help="Number of decks for ablation (default: 6)")
    parser.add_argument("--ablation-repeats", type=int, default=3, help="Repeats per temperature in ablation (default: 3)")
    parser.add_argument(
        "--ablation-temps",
        nargs="+",
        type=float,
        default=[0.0, 0.7],
        help="Temperatures for ablation (default: 0.0 0.7)",
    )
    parser.add_argument(
        "--ablation-prompt",
        default="card_text",
        choices=["names_only", "card_text"],
        help="Prompt strategy for temperature ablation (default: card_text)",
    )
    parser.add_argument("--strict-start-of-game", action="store_true", help="Enable strict Start-of-Game validation")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing deck result files")
    parser.add_argument("--dry-run", action="store_true", help="Run offline with mock LLM (free)")
    args = parser.parse_args(argv)

    suffix = "__dryrun" if args.dry_run else ""

    if args.mode == "pilot":
        pilot_decks = [ROOT / "data" / "decks.json"]
        if not pilot_decks[0].exists():
            print(f"ERROR: {pilot_decks[0]} not found.")
            return 1
        for model in args.models:
            for prompt in args.prompts:
                run_id = f"pilot__{model}__{prompt}__{args.date_tag}{suffix}"
                rc = run_combo(
                    model=model,
                    prompt=prompt,
                    deck_files=pilot_decks,
                    run_id=run_id,
                    temperature=0.0,
                    repeats=1,
                    limit=args.pilot_limit,
                    strict_start_of_game=args.strict_start_of_game,
                    overwrite=args.overwrite,
                    dry_run=args.dry_run,
                )
                if rc != 0:
                    return rc

    if args.mode in ("main", "all"):
        deck_files = existing_deck_files(DEFAULT_DECK_FILES)
        if not deck_files:
            print("ERROR: No dataset files found under data/.")
            return 1
        print("Main experiment deck files:", ", ".join(p.name for p in deck_files))
        for model in args.models:
            for prompt in args.prompts:
                run_id = f"{model}__{prompt}__{args.date_tag}{suffix}"
                rc = run_combo(
                    model=model,
                    prompt=prompt,
                    deck_files=deck_files,
                    run_id=run_id,
                    temperature=0.0,
                    repeats=1,
                    limit=None,
                    strict_start_of_game=args.strict_start_of_game,
                    overwrite=args.overwrite,
                    dry_run=args.dry_run,
                )
                if rc != 0:
                    return rc

    if args.mode in ("ablation", "all"):
        ablation_decks = [ROOT / "data" / "decks.json"]
        if not ablation_decks[0].exists():
            print(f"ERROR: {ablation_decks[0]} not found.")
            return 1
        for model in args.models:
            for temp in args.ablation_temps:
                t_tag = f"t{temp:g}".replace(".", "p")
                run_id = f"ablation__{model}__{args.ablation_prompt}__{t_tag}__{args.date_tag}{suffix}"
                rc = run_combo(
                    model=model,
                    prompt=args.ablation_prompt,
                    deck_files=ablation_decks,
                    run_id=run_id,
                    temperature=temp,
                    repeats=args.ablation_repeats,
                    limit=args.ablation_limit,
                    strict_start_of_game=args.strict_start_of_game,
                    overwrite=args.overwrite,
                    dry_run=args.dry_run,
                )
                if rc != 0:
                    return rc

    return run_check_formats()


if __name__ == "__main__":
    sys.exit(main())
