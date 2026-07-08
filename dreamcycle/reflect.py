"""Reflection layer: distill this period's git commits (and dated notes) into
candidate new knowledge/constraints. Proposals only — never auto-written to
long-term memory. Every candidate carries its evidence source.

Falls back to a raw heuristic (list commits/lines verbatim) when no LLM is
configured or the LLM call fails.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import config
from .adapters.base import build_llm

SYS = (
    "You curate an engineering memory base. From this period's git commits and "
    "dated notes, extract candidate 'new knowledge' or 'new constraints/decisions' "
    "worth persisting. Rules: (1) every item MUST cite its evidence source (the "
    "commit hash or note filename given in the input) — no source, no output; "
    "(2) only genuinely durable items, skip chores; (3) do not invent. Output a "
    'JSON array, each {"claim":..., "category":"knowledge|constraint|decision", '
    '"evidence":..., "confidence":0-1}. Max 12 items.'
)


def gather_git(ws, days):
    try:
        r = subprocess.run(["git", "-C", ws, "log", f"--since={days} days ago",
                            "--no-merges", "--pretty=format:%h|%s"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return []
        return [{"source": f"commit {h}", "text": s.strip()}
                for line in r.stdout.splitlines() if "|" in line
                for h, s in [line.split("|", 1)]]
    except Exception:  # noqa: BLE001
        return []


def reflect(cfg, days):
    ws = cfg["paths"]["workspace"]
    items = gather_git(ws, days)
    res = {"period_days": days, "input_count": len(items), "distilled": False,
           "candidates": []}
    if not items:
        return res
    rc = cfg.get("reflect", {})
    try:
        llm = build_llm(rc.get("llm", {"kind": "anthropic"}))
        payload = "\n".join(f"[{it['source']}] {it['text']}" for it in items[:200])
        text = llm.complete(SYS, f"This period's material:\n\n{payload}")
        mo = re.search(r"\[.*\]", text, re.S)
        if not mo:
            raise ValueError("no JSON array in reply")
        res.update(distilled=True, candidates=json.loads(mo.group(0)))
        return res
    except Exception as e:  # noqa: BLE001
        res["llm_error"] = str(e)[:120]
    # heuristic fallback
    res["candidates"] = [{"claim": it["text"], "category": "raw",
                          "evidence": it["source"], "confidence": None}
                         for it in items[:30]]
    return res
