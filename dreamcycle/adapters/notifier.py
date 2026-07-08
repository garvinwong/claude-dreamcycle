"""Notifier implementations.

- console : print to stdout (default; always works)
- file    : append text reports to a file, save images beside it
- telegram: send via Telegram Bot API (token/chat from env)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .base import Notifier


class ConsoleNotifier(Notifier):
    def __init__(self, cfg=None):
        pass

    def send_text(self, text: str) -> None:
        print(text)

    def send_image(self, path: str, caption: str = "") -> None:
        print(f"{caption}\n[image saved] {path}".strip())


class FileNotifier(Notifier):
    def __init__(self, cfg=None):
        self.path = Path((cfg or {}).get("path", "dreamcycle-notifications.log"))

    def send_text(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n\n")

    def send_image(self, path: str, caption: str = "") -> None:
        self.send_text(f"{caption}\n[image] {path}".strip())


class TelegramNotifier(Notifier):
    """Env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
    Long images often exceed sendPhoto limits -> auto fall back to sendDocument."""

    def __init__(self, cfg=None):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    def _require(self):
        if not (self.token and self.chat):
            raise RuntimeError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")

    def send_text(self, text: str) -> None:
        import requests
        self._require()
        # plain text (no parse_mode) so '<', '&' etc. never trip HTML parsing
        r = requests.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json={"chat_id": self.chat, "text": text}, timeout=15)
        if not r.ok:
            print(f"[telegram] sendMessage failed: {r.status_code} {r.text[:120]}",
                  file=sys.stderr)

    def send_image(self, path: str, caption: str = "") -> None:
        import requests
        self._require()
        for method, field in (("sendPhoto", "photo"), ("sendDocument", "document")):
            try:
                with open(path, "rb") as fh:
                    r = requests.post(
                        f"https://api.telegram.org/bot{self.token}/{method}",
                        data={"chat_id": self.chat, "caption": caption[:1024]},
                        files={field: fh}, timeout=60)
                if r.ok:
                    return
            except Exception as e:  # noqa: BLE001
                print(f"[telegram] {method} error: {e}", file=sys.stderr)
        # last resort: text so the report is never silently dropped
        self.send_text(f"{caption}\n[image could not be sent] {path}".strip())


REGISTRY = {
    "console": ConsoleNotifier,
    "file": FileNotifier,
    "telegram": TelegramNotifier,
}
