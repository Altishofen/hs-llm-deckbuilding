"""Unified LLM client for Project A4 (R3 — LLM Integration).

Supports:
- Model 1 (Closed): Gemini 4 Hydrogen via Google AI Studio (OpenAI-compatible)
- Model 2 (Open-source): DeepSeek-V4.1-Flash via DeepSeek API (OpenAI-compatible)
- (Legacy 'claude' alias also retained for backward compatibility with unit tests)
- Automatic retries with exponential backoff on rate limits (429) and transient errors (5xx/network)
- Fixed low temperature (default 0.0) for reproducibility
- Disk-based response caching (.cache/llm/) to avoid paying twice for identical prompts
- Token usage & cost_usd accounting
- Free offline --dry-run mode for pipeline development and testing
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_CACHE_DIR = ROOT / ".cache" / "llm"

# USD per 1M tokens (from docs/models.md; conservative standard/peak rates)
PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini": (1.50, 7.50),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-4-neon": (3.00, 15.00),
    "claude": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "deepseek": (0.30, 1.20),
    "deepseek-flash": (0.30, 1.20),
    "deepseek-v4.1-flash-1017": (0.30, 1.20),
}


@dataclass(frozen=True)
class ModelConfig:
    alias: str
    api_key: str
    base_url: str
    model: str
    input_cost_per_1m: float
    output_cost_per_1m: float


@dataclass
class LLMResponse:
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_s: float
    cached: bool = False


def get_model_config(model_name: str) -> ModelConfig:
    """Resolve a short alias ('gemini', 'deepseek') or exact model ID into a ModelConfig."""
    key = model_name.strip().lower()
    if key in ("gemini", "gemini-4-hydrogen", "gemini-helium", "gemini-4-neon", "model_a", "modela"):
        model_id = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip()
        in_p, out_p = PRICING_PER_1M.get(model_id.lower(), PRICING_PER_1M["gemini"])
        return ModelConfig(
            alias="gemini",
            api_key=(os.getenv("GEMINI_API_KEY") or os.getenv("MODEL_A_API_KEY") or "").strip(),
            base_url=os.getenv(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai",
            ).rstrip("/"),
            model=model_id,
            input_cost_per_1m=in_p,
            output_cost_per_1m=out_p,
        )
    if key in ("claude", "claude-sonnet-5-5"):
        model_id = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5").strip()
        in_p, out_p = PRICING_PER_1M.get(model_id.lower(), PRICING_PER_1M["claude"])
        return ModelConfig(
            alias="claude",
            api_key=(os.getenv("CLAUDE_API_KEY") or os.getenv("MODEL_A_API_KEY") or "").strip(),
            base_url=os.getenv("CLAUDE_BASE_URL", "https://opencode.ai/zen/v1").rstrip("/"),
            model=model_id,
            input_cost_per_1m=in_p,
            output_cost_per_1m=out_p,
        )
    if key in ("deepseek", "deepseek-flash", "deepseek-v4.1-flash-1017", "model_b", "modelb"):
        model_id = os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip()
        in_p, out_p = PRICING_PER_1M.get(model_id.lower(), PRICING_PER_1M["deepseek"])
        return ModelConfig(
            alias="deepseek",
            api_key=(os.getenv("DEEPSEEK_API_KEY") or os.getenv("MODEL_B_API_KEY") or "").strip(),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/"),
            model=model_id,
            input_cost_per_1m=in_p,
            output_cost_per_1m=out_p,
        )
    raise ValueError(
        f"Unknown model '{model_name}'. Supported aliases: 'gemini', 'deepseek' (or legacy 'claude')."
    )


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    input_cost_per_1m: float,
    output_cost_per_1m: float,
) -> float:
    cost = (input_tokens * input_cost_per_1m + output_tokens * output_cost_per_1m) / 1_000_000.0
    return round(cost, 6)


class LLMClient:
    """OpenAI-compatible LLM client with disk caching, retries, and dry-run support."""

    def __init__(
        self,
        model_name: str,
        *,
        temperature: float = 0.0,
        max_tokens: int = 8192,
        timeout_s: int = 180,
        max_retries: int = 4,
        retry_base_delay_s: float = 2.0,
        use_cache: bool = True,
        cache_dir: Path = DEFAULT_CACHE_DIR,
        dry_run: bool = False,
    ) -> None:
        self.config = get_model_config(model_name)
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.retry_base_delay_s = retry_base_delay_s
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir)
        self.dry_run = dry_run

        if not self.dry_run and not self.config.api_key:
            raise RuntimeError(
                f"Missing API key for '{self.config.alias}'. "
                f"Set it in .env or run with --dry-run."
            )

    def _cache_key(self, messages: list[dict[str, str]], json_mode: bool) -> str:
        payload = {
            "base_url": self.config.base_url,
            "model": self.config.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "json_mode": json_mode,
            "messages": messages,
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _read_cache(self, key: str) -> LLMResponse | None:
        path = self.cache_dir / f"{key}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return LLMResponse(
            content=data["content"],
            model=data["model"],
            input_tokens=int(data["input_tokens"]),
            output_tokens=int(data["output_tokens"]),
            cost_usd=float(data["cost_usd"]),
            latency_s=0.0,
            cached=True,
        )

    def _write_cache(self, key: str, response: LLMResponse) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self.cache_dir / f"{key}.json"
        path.write_text(
            json.dumps(asdict(response), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _dry_run_response(self, messages: list[dict[str, str]]) -> LLMResponse:
        """Return a deterministic schema-valid mock JSON suggestion without calling any API."""
        # Pick the first card name mentioned in the deck section if possible, else a placeholder.
        first_card = "Example Card A"
        for msg in messages:
            for line in msg.get("content", "").splitlines():
                stripped = line.strip()
                if stripped.startswith("- ") and "x " in stripped:
                    # e.g. "- 2x Example Card A" or "- 2x Example Card A | ..."
                    after_x = stripped.split("x ", 1)[1]
                    first_card = after_x.split("|", 1)[0].strip()
                    break
            else:
                continue
            break

        mock_obj = {
            "analysis": {
                "strategy_summary": "[DRY-RUN] Deterministic mock analysis for pipeline verification.",
                "synergies": ["[DRY-RUN] Early curve synergy"],
                "weaknesses": [f"[DRY-RUN] '{first_card}' is a placeholder candidate for substitution."],
            },
            "changes": [
                {
                    "remove": first_card,
                    "add": first_card,
                    "reason": "[DRY-RUN] No-op legal substitution for offline testing.",
                }
            ],
        }
        content = json.dumps(mock_obj, ensure_ascii=False)
        est_in = sum(len(m.get("content", "")) for m in messages) // 4
        est_out = len(content) // 4
        return LLMResponse(
            content=content,
            model=f"{self.config.model}-dry-run",
            input_tokens=est_in,
            output_tokens=est_out,
            cost_usd=0.0,
            latency_s=0.0,
            cached=False,
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = True,
    ) -> LLMResponse:
        """Send chat messages and return an LLMResponse (using disk cache when enabled)."""
        if self.dry_run:
            return self._dry_run_response(messages)

        cache_key = self._cache_key(messages, json_mode)
        if self.use_cache:
            cached = self._read_cache(cache_key)
            if cached is not None:
                return cached

        payload: dict[str, Any] = {
            "model": self.config.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": messages,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.config.base_url}/chat/completions"

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_s,
                )
                elapsed = time.perf_counter() - t0

                # Some gateways reject response_format for certain models; fall back once without it.
                if resp.status_code == 400 and json_mode and "response_format" in resp.text.lower():
                    payload.pop("response_format", None)
                    json_mode = False
                    continue

                # Retry on rate limit (429) or transient server errors (5xx)
                if resp.status_code in (429, 500, 502, 503, 504):
                    if attempt < self.max_retries:
                        retry_after = resp.headers.get("Retry-After")
                        delay = (
                            float(retry_after)
                            if retry_after and retry_after.replace(".", "", 1).isdigit()
                            else self.retry_base_delay_s * (2 ** attempt)
                        )
                        time.sleep(delay)
                        continue
                    resp.raise_for_status()

                resp.raise_for_status()
                body = resp.json()

                content = body["choices"][0]["message"]["content"]
                returned_model = body.get("model", self.config.model)
                usage = body.get("usage", {}) or {}
                in_tokens = int(usage.get("prompt_tokens", 0))
                out_tokens = int(usage.get("completion_tokens", 0))
                cost = estimate_cost_usd(
                    in_tokens,
                    out_tokens,
                    self.config.input_cost_per_1m,
                    self.config.output_cost_per_1m,
                )

                result = LLMResponse(
                    content=content,
                    model=returned_model,
                    input_tokens=in_tokens,
                    output_tokens=out_tokens,
                    cost_usd=cost,
                    latency_s=round(elapsed, 3),
                    cached=False,
                )
                if self.use_cache:
                    self._write_cache(cache_key, result)
                return result

            except (requests.RequestException, KeyError, ValueError) as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(self.retry_base_delay_s * (2 ** attempt))
                    continue
                raise RuntimeError(
                    f"LLM API call failed after {self.max_retries + 1} attempt(s) "
                    f"for model '{self.config.model}': {last_err}"
                ) from exc

        raise RuntimeError(f"LLM API call failed: {last_err}")
