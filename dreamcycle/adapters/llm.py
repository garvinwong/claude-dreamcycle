"""LLM implementations for the reflection layer.

- anthropic : Claude via the Messages API (default)
- command   : shell out to a CLI (prompt on stdin -> text on stdout)
"""
from __future__ import annotations

import subprocess

from . import _anthropic
from .base import LLM


class AnthropicLLM(LLM):
    def __init__(self, cfg=None):
        self.model = (cfg or {}).get("model")

    def complete(self, system_prompt, user_prompt, timeout=120):
        return _anthropic.call(system_prompt, user_prompt,
                               model=self.model, timeout=timeout)


class CommandLLM(LLM):
    def __init__(self, cfg=None):
        cfg = cfg or {}
        self.cmd = cfg["cmd"]

    def complete(self, system_prompt, user_prompt, timeout=120):
        doc = system_prompt + "\n\n" + user_prompt
        cp = subprocess.run(self.cmd, input=doc, capture_output=True,
                            text=True, timeout=timeout)
        if cp.returncode != 0 and not cp.stdout.strip():
            raise RuntimeError(f"LLM command exit {cp.returncode}: {cp.stderr[:160]}")
        return cp.stdout.strip()


REGISTRY = {
    "anthropic": AnthropicLLM,
    "command": CommandLLM,
}
