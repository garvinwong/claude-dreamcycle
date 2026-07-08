"""Reviewer implementations (co-review gate judges).

- anthropic : ask a Claude model via the Messages API (default)
- command   : shell out to any CLI that reads a prompt on stdin and prints text
              (generic form of "pipe the manifest to some agent CLI"); lets you
              wire in a local model, another vendor's CLI, etc.
"""
from __future__ import annotations

import json
import re
import subprocess

from . import _anthropic
from .base import Reviewer


def parse_verdicts(text: str) -> dict[str, dict]:
    """Tolerant parse: the reply may wrap the JSON array in prose or emit several
    fragments. Scan every '[' and take the first array of objects that decodes."""
    dec = json.JSONDecoder()
    arr = None
    for i, ch in enumerate(text):
        if ch != "[":
            continue
        try:
            cand, _ = dec.raw_decode(text[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(cand, list) and cand and isinstance(cand[0], dict):
            arr = cand
            break
    if arr is None:
        raise ValueError("no JSON array of verdicts found in reply")
    out = {}
    for v in arr:
        if isinstance(v, dict) and "id" in v and v.get("verdict") in ("approve", "reject"):
            out[v["id"]] = {"verdict": v["verdict"], "reason": v.get("reason", "")}
    return out


def _payload(items: list[dict]) -> str:
    slim = [{"id": it["id"], "action": it["action"], "name": it["name"],
             "rationale": it.get("rationale", "")} for it in items]
    return "Manifest:\n" + json.dumps(slim, ensure_ascii=False, indent=2)


class AnthropicReviewer(Reviewer):
    def __init__(self, cfg=None):
        cfg = cfg or {}
        self.name = cfg.get("name", "anthropic")
        self.model = cfg.get("model")

    def review(self, items, system_prompt):
        text = _anthropic.call(system_prompt, _payload(items), model=self.model)
        return parse_verdicts(text)


class CommandReviewer(Reviewer):
    """cfg: {"kind":"command","name":"...","cmd":["mycli","--flag"]}.
    The prompt is written to the process's stdin; stdout is parsed for verdicts."""

    def __init__(self, cfg=None):
        cfg = cfg or {}
        self.name = cfg.get("name", "command")
        self.cmd = cfg["cmd"]
        self.timeout = cfg.get("timeout", 300)

    def review(self, items, system_prompt):
        doc = system_prompt + "\n\n" + _payload(items)
        cp = subprocess.run(self.cmd, input=doc, capture_output=True,
                            text=True, timeout=self.timeout)
        if cp.returncode != 0 and not cp.stdout.strip():
            raise RuntimeError(f"{self.name} exit {cp.returncode}: {cp.stderr[:160]}")
        return parse_verdicts(cp.stdout)


REGISTRY = {
    "anthropic": AnthropicReviewer,
    "command": CommandReviewer,
}
