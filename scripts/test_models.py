"""Stage 1 smoke test for the two selected LLMs (R3).

Usage:
  python scripts/test_models.py                 # test both models
  python scripts/test_models.py --model gemini  # test only Gemini
  python scripts/test_models.py --list-models   # list available model IDs from endpoints
  python scripts/test_models.py --dry-run       # offline check without API calls
"""
import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass
class ModelConfig:
    alias: str
    api_key: str
    base_url: str
    model: str


def load_configs() -> dict[str, ModelConfig]:
    return {
        "gemini": ModelConfig(
            alias="gemini",
            api_key=(os.getenv("GEMINI_API_KEY") or os.getenv("MODEL_A_API_KEY") or "").strip(),
            base_url=os.getenv(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai",
            ).rstrip("/"),
            model=os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip(),
        ),
        "deepseek": ModelConfig(
            alias="deepseek",
            api_key=(os.getenv("DEEPSEEK_API_KEY") or os.getenv("MODEL_B_API_KEY") or "").strip(),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/"),
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip(),
        ),
    }


def extract_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return json.loads(cleaned)


def list_models(cfg: ModelConfig) -> None:
    print(f"\n[{cfg.alias}] GET {cfg.base_url}/models")
    if not cfg.api_key:
        print("  SKIP: API key is empty in .env")
        return
    resp = requests.get(
        f"{cfg.base_url}/models",
        headers={"Authorization": f"Bearer {cfg.api_key}"},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    items = data.get("data", data) if isinstance(data, dict) else data
    ids = [m.get("id", str(m)) if isinstance(m, dict) else str(m) for m in items]
    relevant = [
        i
        for i in ids
        if any(k in i.lower() for k in ("gemini", "hydrogen", "helium", "neon", "deepseek", "flash"))
    ]
    shown = relevant if relevant else ids[:20]
    print(f"  Found {len(ids)} models (showing {len(shown)} relevant):")
    for mid in shown:
        print(f"    - {mid}")


def run_smoke_test(cfg: ModelConfig, dry_run: bool = False) -> bool:
    print(f"\n[{cfg.alias}] Testing model={cfg.model} @ {cfg.base_url}")
    if dry_run:
        fake = {
            "game": "Hearthstone",
            "format": "STANDARD",
            "deck_size": 30,
            "ok": True,
        }
        print(f"  DRY-RUN OK | parsed JSON: {json.dumps(fake)}")
        return True

    if not cfg.api_key:
        print(f"  FAIL: Missing API key for '{cfg.alias}' in .env")
        return False

    payload = {
        "model": cfg.model,
        "temperature": 0,
        "max_tokens": 150,
        "messages": [
            {
                "role": "system",
                "content": "You are a Hearthstone deckbuilding assistant. Reply ONLY with valid JSON, no markdown.",
            },
            {
                "role": "user",
                "content": (
                    'Return a JSON object with keys: "game" ("Hearthstone"), '
                    '"format" ("STANDARD"), "deck_size" (30), and "ok" (true).'
                ),
            },
        ],
    }

    t0 = time.perf_counter()
    try:
        resp = requests.post(
            f"{cfg.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {cfg.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=60,
        )
        elapsed = time.perf_counter() - t0
        if resp.status_code != 200:
            print(f"  FAIL: HTTP {resp.status_code} ({elapsed:.2f}s): {resp.text[:400]}")
            return False

        body = resp.json()
        returned_model = body.get("model", "unknown")
        usage = body.get("usage", {})
        content = body["choices"][0]["message"]["content"]
        parsed = extract_json(content)

        print(f"  OK ({elapsed:.2f}s)")
        print(f"  Returned model ID : {returned_model}")
        print(
            f"  Tokens            : in={usage.get('prompt_tokens', '?')}, "
            f"out={usage.get('completion_tokens', '?')}"
        )
        print(f"  Parsed JSON       : {json.dumps(parsed)}")
        return True
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        print(f"  FAIL ({elapsed:.2f}s): {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 1 LLM connectivity and JSON smoke test.")
    parser.add_argument("--model", choices=["all", "gemini", "deepseek"], default="all")
    parser.add_argument("--list-models", action="store_true", help="List available models from each endpoint")
    parser.add_argument("--dry-run", action="store_true", help="Run offline check without API calls")
    args = parser.parse_args()

    configs = load_configs()
    targets = list(configs.values()) if args.model == "all" else [configs[args.model]]

    if args.list_models:
        for cfg in targets:
            try:
                list_models(cfg)
            except Exception as exc:
                print(f"  ERROR listing models for {cfg.alias}: {exc}")
        return 0

    all_ok = True
    for cfg in targets:
        ok = run_smoke_test(cfg, dry_run=args.dry_run)
        all_ok = all_ok and ok

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
