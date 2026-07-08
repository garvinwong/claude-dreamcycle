"""Shared Anthropic Messages API call (used by the default Reviewer and LLM).

Uses plain HTTP so the only runtime dependency is `requests`; no SDK required.
Reads ANTHROPIC_API_KEY from the environment.
"""
from __future__ import annotations

import os

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-4-5"


def call(system: str, user: str, model: str | None = None,
         max_tokens: int = 4096, timeout: int = 120) -> str:
    import requests  # local import: only needed for this adapter

    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    resp = requests.post(
        API_URL,
        headers={"x-api-key": key, "anthropic-version": API_VERSION,
                 "content-type": "application/json"},
        json={"model": model or DEFAULT_MODEL, "max_tokens": max_tokens,
              "system": system, "messages": [{"role": "user", "content": user}]},
        timeout=timeout,
    )
    if not resp.ok:
        raise RuntimeError(f"Anthropic API {resp.status_code}: {resp.text[:200]}")
    data = resp.json()
    # concatenate text blocks (ignore tool/thinking blocks if any)
    parts = [b.get("text", "") for b in data.get("content", [])
             if b.get("type") == "text"]
    text = "".join(parts).strip()
    if not text:
        raise RuntimeError("Anthropic API returned no text content")
    return text
