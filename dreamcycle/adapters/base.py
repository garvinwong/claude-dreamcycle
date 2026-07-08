"""Adapter interfaces for dreamcycle.

dreamcycle's core logic is provider-agnostic. All I/O to the outside world —
sending notifications, asking an LLM to review a change, or distilling notes —
goes through these three small interfaces. Ship-your-own implementations by
subclassing and registering them in your config.

Design rules:
- Secrets come from the environment, never from config files.
- Everything degrades gracefully: a missing key or unreachable service must
  raise a clear error that the caller can catch and fall back from, never crash
  the whole sleep cycle.
"""
from __future__ import annotations

import abc
from typing import Any


class Notifier(abc.ABC):
    """Delivers a report to the operator (console, file, chat, ...)."""

    @abc.abstractmethod
    def send_text(self, text: str) -> None: ...

    def send_image(self, path: str, caption: str = "") -> None:
        """Optional. Default: announce the path via send_text so no report is lost
        even when the notifier has no image channel."""
        self.send_text(f"{caption}\n[image] {path}".strip())


class Reviewer(abc.ABC):
    """An independent judge of a semantic-cleanup manifest.

    Given a list of proposed actions, returns a verdict per item. Used by the
    co-review gate: independent reviewers vote, and only items with enough
    agreeing approvals are auto-executed. Reviewers should be *conservative* —
    reject when in doubt.
    """

    name: str = "reviewer"

    @abc.abstractmethod
    def review(self, items: list[dict], system_prompt: str) -> dict[str, dict]:
        """Return {item_id: {"verdict": "approve"|"reject", "reason": str}}.
        Raise on failure so the gate can fall back (fail-safe -> owner)."""


class LLM(abc.ABC):
    """A single-shot text model, used by the reflection layer to distill
    this period's notes/commits into memory candidates."""

    @abc.abstractmethod
    def complete(self, system_prompt: str, user_prompt: str,
                 timeout: int = 120) -> str:
        """Return the model's text. Raise on failure; callers fall back to a
        non-LLM heuristic."""


# --- factory ---------------------------------------------------------------
# Config selects adapters by name; unknown names raise so misconfig is loud.

def build_notifier(cfg: dict[str, Any]) -> Notifier:
    from . import notifier as m
    kind = (cfg or {}).get("kind", "console")
    return m.REGISTRY[kind](cfg or {})


def build_reviewer(spec: Any) -> Reviewer:
    from . import reviewer as m
    cfg = {"kind": spec} if isinstance(spec, str) else dict(spec or {})
    kind = cfg.get("kind", "anthropic")
    return m.REGISTRY[kind](cfg)


def build_llm(cfg: dict[str, Any]) -> LLM:
    from . import llm as m
    cfg = cfg or {}
    kind = cfg.get("kind", "anthropic")
    return m.REGISTRY[kind](cfg)
