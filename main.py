"""Entrypoint for the Star Cineplex Bali Arcade Hall 3 Telegram Ticket Alert Bot."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from src.bot_runner import run_session
from src.state_store import load_state, save_state
from src.telegram_client import TelegramClient


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Star Cineplex Bali Arcade Hall 3 ticket alert monitor."
    )
    parser.add_argument(
        "--session-seconds",
        type=int,
        default=240,
        help="How long this runner session stays active (0 = single check pass).",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=Path("state/state.json"),
        help="Path to persistent state JSON file.",
    )
    return parser.parse_args()


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print(
            "ERROR: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID environment variables are required.",
            file=sys.stderr,
        )
        return 1

    args = parse_args()
    state = load_state(args.state_file)
    tg = TelegramClient(bot_token=token, chat_id=chat_id)

    try:
        run_session(
            state=state,
            tg=tg,
            session_seconds=args.session_seconds,
            save_fn=lambda s: save_state(args.state_file, s),
        )
    finally:
        save_state(args.state_file, state)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
