"""Stage 4 cost & efficiency report generator for Project A4 (R3 — Plan v3).

Scans results/<run_id>/*.json and run_summary.log to compute per-(group, model, prompt, temp)
metrics: decks, 1st-attempt legality, final legality, avg attempts, malformed JSON events,
avg/total tokens, avg/total cost_usd, and elapsed seconds.

Usage:
  python scripts/cost_report.py
  python scripts/cost_report.py --results-dir results --csv results/cost_summary.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RESULTS_DIR = ROOT / "results"


def parse_summary_log(log_path: Path) -> dict[str, str]:
    meta: dict[str, str] = {}
    if not log_path.exists():
        return meta
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


def classify_run(run_id: str) -> str:
    lower = run_id.lower()
    if lower.startswith("ablation__"):
        return "ablation"
    if lower.startswith("pilot__"):
        return "pilot"
    return "main"


def collect_metrics(results_dir: Path, include_dry_run: bool = False) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str, str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "runs": 0,
            "decks": 0,
            "legal_first": 0,
            "legal_final": 0,
            "total_attempts": 0,
            "malformed_json": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "elapsed_s": 0.0,
        }
    )

    if not results_dir.exists():
        return []

    for run_dir in sorted(p for p in results_dir.iterdir() if p.is_dir()):
        run_id = run_dir.name
        if not include_dry_run and "dryrun" in run_id.lower():
            continue

        json_files = sorted(run_dir.glob("*.json"))
        if not json_files:
            continue

        log_meta = parse_summary_log(run_dir / "run_summary.log")
        temp = log_meta.get("temperature", "0.0")
        malformed = int(log_meta.get("malformed_json_events", "0") or 0)
        elapsed_s = float(log_meta.get("elapsed_seconds", "0.0") or 0.0)
        run_type = classify_run(run_id)

        first_rec = json.loads(json_files[0].read_text(encoding="utf-8"))
        model = str(first_rec.get("model", log_meta.get("model", "unknown")))
        prompt = str(first_rec.get("prompt_strategy", log_meta.get("prompt_strategy", "unknown")))

        b = buckets[(run_type, model, prompt, temp)]
        b["runs"] += 1
        b["malformed_json"] += malformed
        b["elapsed_s"] += elapsed_s

        for jf in json_files:
            rec = json.loads(jf.read_text(encoding="utf-8"))
            b["decks"] += 1
            attempts = int(rec.get("attempts", 1))
            is_legal = bool(rec.get("validation", {}).get("is_legal", False))
            if is_legal:
                b["legal_final"] += 1
                if attempts == 1:
                    b["legal_first"] += 1
            b["total_attempts"] += attempts
            usage = rec.get("usage", {}) or {}
            b["input_tokens"] += int(usage.get("input_tokens", 0))
            b["output_tokens"] += int(usage.get("output_tokens", 0))
            b["cost_usd"] += float(usage.get("cost_usd", 0.0))

    rows: list[dict[str, Any]] = []
    for (run_type, model, prompt, temp), b in sorted(buckets.items()):
        n = max(b["decks"], 1)
        rows.append(
            {
                "run_type": run_type,
                "model": model,
                "prompt": prompt,
                "temp": temp,
                "runs": b["runs"],
                "decks": b["decks"],
                "legal_1st_pct": round(100.0 * b["legal_first"] / n, 1),
                "legal_final_pct": round(100.0 * b["legal_final"] / n, 1),
                "avg_attempts": round(b["total_attempts"] / n, 2),
                "malformed_json": b["malformed_json"],
                "avg_in_tok": round(b["input_tokens"] / n, 1),
                "avg_out_tok": round(b["output_tokens"] / n, 1),
                "total_cost_usd": round(b["cost_usd"], 4),
                "cost_per_deck_usd": round(b["cost_usd"] / n, 5),
                "elapsed_s": round(b["elapsed_s"], 2),
            }
        )
    return rows


def format_markdown_table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No matching run results found."
    headers = [
        "Type",
        "Model",
        "Prompt",
        "Temp",
        "Decks",
        "1st Legal %",
        "Final Legal %",
        "Avg Att",
        "Bad JSON",
        "Avg In Tok",
        "Avg Out Tok",
        "Total USD",
        "USD/Deck",
        "Time (s)",
    ]
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|",
    ]
    total_cost = 0.0
    total_decks = 0
    for r in rows:
        total_cost += r["total_cost_usd"]
        total_decks += r["decks"]
        lines.append(
            "| "
            + " | ".join(
                [
                    str(r["run_type"]),
                    str(r["model"]),
                    str(r["prompt"]),
                    str(r["temp"]),
                    str(r["decks"]),
                    f"{r['legal_1st_pct']:.1f}%",
                    f"{r['legal_final_pct']:.1f}%",
                    f"{r['avg_attempts']:.2f}",
                    str(r["malformed_json"]),
                    f"{r['avg_in_tok']:.0f}",
                    f"{r['avg_out_tok']:.0f}",
                    f"${r['total_cost_usd']:.4f}",
                    f"${r['cost_per_deck_usd']:.5f}",
                    f"{r['elapsed_s']:.1f}",
                ]
            )
            + " |"
        )
    lines.append(f"\n**Grand Total:** {total_decks} deck evaluations · **${total_cost:.4f} USD**")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate cost and efficiency table from results/ (R3).")
    parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR), help="Directory containing run_id folders")
    parser.add_argument("--csv", default=None, help="Optional output CSV path (e.g. results/cost_summary.csv)")
    parser.add_argument("--include-dry-run", action="store_true", help="Include *dryrun* folders in the report")
    args = parser.parse_args(argv)

    results_dir = Path(args.results_dir)
    if not results_dir.is_absolute():
        results_dir = ROOT / results_dir

    rows = collect_metrics(results_dir, include_dry_run=args.include_dry_run)
    print(format_markdown_table(rows))

    if args.csv and rows:
        csv_path = Path(args.csv)
        if not csv_path.is_absolute():
            csv_path = ROOT / csv_path
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nSaved CSV report to {csv_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
