"""Telegram Bot API wrapper using HTTP long-polling and HTML formatting."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any

import requests


@dataclass(frozen=True)
class TelegramCommand:
    """Normalized incoming Telegram command from the authorized chat."""

    update_id: int
    chat_id: str
    text: str


class TelegramClient:
    """Minimal, resilient Telegram Bot API client."""

    def __init__(self, bot_token: str, chat_id: str) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = str(chat_id).strip()
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.session = requests.Session()

    def send_message(self, text: str, disable_notification: bool = False) -> bool:
        """Send an HTML-escaped Telegram message to the configured chat."""
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "disable_notification": disable_notification,
        }
        try:
            resp = self.session.post(
                f"{self.base_url}/sendMessage",
                json=payload,
                timeout=15,
            )
            if resp.status_code != 200:
                return False
            data = resp.json()
            return bool(data.get("ok"))
        except Exception:
            return False

    def get_commands(self, last_update_id: int, timeout: int = 0) -> tuple[list[TelegramCommand], int]:
        """Fetch new updates and return commands strictly from the authorized chat ID."""
        params: dict[str, Any] = {
            "offset": last_update_id + 1 if last_update_id else 0,
            "timeout": timeout,
            "allowed_updates": ["message"],
        }
        try:
            resp = self.session.get(
                f"{self.base_url}/getUpdates",
                params=params,
                timeout=timeout + 10,
            )
            if resp.status_code != 200:
                return [], last_update_id
            data = resp.json()
            if not data.get("ok"):
                return [], last_update_id
        except Exception:
            return [], last_update_id

        commands: list[TelegramCommand] = []
        newest_id = last_update_id

        for update in data.get("result", []):
            uid = int(update.get("update_id", 0))
            if uid > newest_id:
                newest_id = uid
            msg = update.get("message") or {}
            msg_chat_id = str((msg.get("chat") or {}).get("id", "")).strip()
            text = (msg.get("text") or "").strip()
            # Security check: ignore messages from any unauthorized chat.
            if msg_chat_id == self.chat_id and text.startswith("/"):
                commands.append(TelegramCommand(update_id=uid, chat_id=msg_chat_id, text=text))

        return commands, newest_id


def escape_html(value: str) -> str:
    """Escape dynamic text safely for Telegram HTML parse_mode."""
    return html.escape(str(value), quote=False)
