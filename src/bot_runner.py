"""Core orchestration loop for ticket checks, alerts, repeats, and Telegram commands."""

from __future__ import annotations

import time
from typing import Any, Callable

from src.config import (
    BRANCH_DISPLAY_NAME,
    DEFAULT_BOOKING_URL,
    FAILURE_WARNING_THRESHOLD,
    HEARTBEAT_SECONDS,
    MODE_INTERVALS,
    MOVIE_DISPLAY_NAME,
    REPEAT_ALERT_SECONDS,
)
from src.scraper import ScrapeSummary, ShowFinding, run_scrape_cycle
from src.state_store import format_bst
from src.telegram_client import TelegramClient, TelegramCommand, escape_html


def _format_finding_block(finding: ShowFinding, header: str) -> str:
    dates_str = ", ".join(finding.dates) if finding.dates else "Check booking page"
    times_str = ", ".join(finding.showtimes) if finding.showtimes else "Booking link active"
    return (
        f"<b>{escape_html(header)}</b>\n"
        f"🎬 <b>Movie:</b> {escape_html(finding.movie)}\n"
        f"📍 <b>Branch:</b> {escape_html(finding.branch)}\n"
        f"🏟️ <b>Hall:</b> {escape_html(finding.hall)}\n"
        f"📅 <b>Date(s):</b> {escape_html(dates_str)}\n"
        f"⏰ <b>Showtimes:</b> {escape_html(times_str)}\n"
        f"🎟️ <b>Book Now:</b> {escape_html(finding.booking_url)}"
    )


def format_primary_alert(findings: list[ShowFinding], is_test: bool = False) -> str:
    """Build the loud Hall 3 Telegram alert message."""
    prefix = "🧪 [TEST SIMULATION] " if is_test else "🚨 "
    blocks = [_format_finding_block(f, f"{prefix}HALL 3 TICKETS LIVE!") for f in findings]
    return "\n\n".join(blocks) + "\n\nReply <code>/ack</code> to stop the 2-minute repeat alert."


def format_secondary_alert(findings: list[ShowFinding]) -> str:
    """Build a clearly labeled heads-up for Hall 1 / Hall 2 (non-Hall 3)."""
    blocks = [
        _format_finding_block(
            f,
            f"⚠️ OTHER HALL HEADS-UP ({f.hall} — NOT Hall 3)",
        )
        for f in findings
    ]
    return (
        "\n\n".join(blocks)
        + "\n\nℹ️ <i>This is another hall at Bali Arcade. Bot is still watching for Hall 3.</i>"
    )


def build_status_message(state: dict[str, Any], now_ts: float) -> str:
    """Build the /status report in Bangladesh Standard Time (UTC+6)."""
    mode = state.get("mode", "5m")
    mode_label = "Crunch Mode (1m)" if mode == "1m" else "Standard Mode (5m)"
    hb = "ON" if state.get("heartbeat_enabled", True) else "OFF"
    alert_state = state.get("alert", {})
    if alert_state.get("active") and not alert_state.get("acknowledged"):
        alert_line = "ACTIVE (repeating every 2m — reply /ack to stop)"
    elif alert_state.get("acknowledged"):
        alert_line = "Acknowledged (watching for new showtimes/halls)"
    else:
        alert_line = "Waiting for tickets"

    return (
        "📊 <b>Star Cineplex Ticket Monitor Status</b>\n"
        f"🎬 <b>Movie:</b> {escape_html(MOVIE_DISPLAY_NAME)}\n"
        f"📍 <b>Target:</b> {escape_html(BRANCH_DISPLAY_NAME)} — Hall 3\n"
        f"⚡ <b>Check Mode:</b> <code>{escape_html(mode)}</code> ({escape_html(mode_label)})\n"
        f"💓 <b>Hourly Heartbeat:</b> {hb}\n"
        f"🔢 <b>Total Checks Run:</b> {state.get('total_checks', 0)}\n"
        f"⚠️ <b>Consecutive Failures:</b> {state.get('consecutive_failures', 0)}\n"
        f"🔔 <b>Alert State:</b> {escape_html(alert_line)}\n"
        f"📝 <b>Latest Result:</b> {escape_html(state.get('last_check_result', 'Never'))}\n"
        f"🕒 <b>Last Check (BST):</b> {escape_html(format_bst(state.get('last_check_ts', 0)))}\n"
        f"🕒 <b>Current Time (BST):</b> {escape_html(format_bst(now_ts))}"
    )


def handle_command(
    cmd: TelegramCommand,
    state: dict[str, Any],
    tg: TelegramClient,
    now_ts: float,
) -> bool:
    """Process one Telegram command; return True if an immediate scrape check is requested."""
    parts = cmd.text.split()
    verb = parts[0].split("@")[0].lower()
    arg = parts[1].lower() if len(parts) > 1 else ""
    trigger_immediate_check = False

    if verb in ("/start", "/help"):
        tg.send_message(
            "🎬 <b>Avengers: Doomsday — Bali Arcade Hall 3 Monitor</b>\n\n"
            "<b>Commands:</b>\n"
            "• <code>/status</code> — Latest check result, mode, check count, BST time\n"
            "• <code>/mode 5m</code> — Standard mode (check every 5 minutes)\n"
            "• <code>/mode 1m</code> — Crunch mode (check every 1 minute)\n"
            "• <code>/ack</code> — Stop the 2-minute repeating alert\n"
            "• <code>/heartbeat on</code> | <code>/heartbeat off</code> — Hourly silent updates\n"
            "• <code>/test</code> — Simulate a Hall 3 alert and 2-minute repeat loop",
            disable_notification=True,
        )
    elif verb == "/status":
        tg.send_message(build_status_message(state, now_ts), disable_notification=True)
    elif verb == "/mode":
        if arg in MODE_INTERVALS:
            old_mode = state.get("mode", "5m")
            state["mode"] = arg
            label = "Crunch Mode (every 1 minute)" if arg == "1m" else "Standard Mode (every 5 minutes)"
            tg.send_message(
                f"✅ Check mode switched from <code>{old_mode}</code> to <code>{arg}</code> — {label}.",
                disable_notification=True,
            )
            if arg == "1m" and (now_ts - float(state.get("last_check_ts", 0))) >= 60:
                trigger_immediate_check = True
        else:
            tg.send_message(
                "❓ Usage: <code>/mode 5m</code> or <code>/mode 1m</code>",
                disable_notification=True,
            )
    elif verb == "/ack":
        alert = state["alert"]
        was_active = bool(alert.get("active"))
        alert["active"] = False
        alert["acknowledged"] = True
        alert["is_test"] = False
        if was_active:
            tg.send_message(
                "👍 Alert acknowledged. 2-minute repeat stopped.\n"
                "I will still alert you immediately if new showtimes or halls are added later.",
                disable_notification=True,
            )
        else:
            tg.send_message(
                "ℹ️ No active repeating alert right now. Still monitoring for new drops.",
                disable_notification=True,
            )
    elif verb == "/heartbeat":
        if arg in ("on", "off"):
            enabled = arg == "on"
            state["heartbeat_enabled"] = enabled
            if enabled:
                state["last_heartbeat_ts"] = now_ts
            tg.send_message(
                f"💓 Silent hourly heartbeat turned <b>{arg.upper()}</b>.",
                disable_notification=True,
            )
        else:
            tg.send_message(
                "❓ Usage: <code>/heartbeat on</code> or <code>/heartbeat off</code>",
                disable_notification=True,
            )
    elif verb == "/test":
        sample_finding = ShowFinding(
            movie=MOVIE_DISPLAY_NAME,
            branch="Bali Arcade, Chattogram",
            hall="Hall 3",
            is_primary_hall=True,
            showtimes=("4:00 PM", "7:30 PM"),
            dates=("Test Date",),
            booking_url=DEFAULT_BOOKING_URL,
            source_url=DEFAULT_BOOKING_URL,
        )
        msg = format_primary_alert([sample_finding], is_test=True)
        tg.send_message(msg, disable_notification=False)
        state["alert"] = {
            "active": True,
            "acknowledged": False,
            "is_test": True,
            "last_sent_ts": now_ts,
            "message_text": msg,
            "halls": ["Hall 3"],
            "showtimes": ["4:00 PM", "7:30 PM"],
            "booking_url": DEFAULT_BOOKING_URL,
        }
    else:
        tg.send_message(
            "❓ Unknown command. Send <code>/help</code> to see available commands.",
            disable_notification=True,
        )

    return trigger_immediate_check


def process_scrape_summary(
    summary: ScrapeSummary,
    state: dict[str, Any],
    tg: TelegramClient,
    now_ts: float,
) -> None:
    """Update persistent state from a scrape cycle and send alerts/warnings as needed."""
    state["total_checks"] = int(state.get("total_checks", 0)) + 1
    state["last_check_ts"] = now_ts

    if summary.all_failed:
        state["last_check_ok"] = False
        failures = int(state.get("consecutive_failures", 0)) + 1
        state["consecutive_failures"] = failures
        first_err = next(iter(summary.failed_urls.values()), "Unknown network/site error")
        state["last_check_result"] = f"Check failed on all URLs ({first_err[:120]})"

        last_warned = int(state.get("last_failure_warning_count", 0))
        if failures >= FAILURE_WARNING_THRESHOLD and (
            last_warned == 0 or (failures - last_warned) >= FAILURE_WARNING_THRESHOLD
        ):
            err_lines = "\n".join(
                f"• {escape_html(u)}: {escape_html(e[:120])}"
                for u, e in summary.failed_urls.items()
            )
            tg.send_message(
                f"🚨 <b>SCRAPER WARNING: {failures} Consecutive Failures</b>\n"
                "All target Star Cineplex URLs failed to load or were blocked.\n"
                f"{err_lines}\n\n"
                f"🕒 {escape_html(format_bst(now_ts))}",
                disable_notification=False,
            )
            state["last_failure_warning_count"] = failures
        return

    # At least one target URL succeeded.
    state["last_check_ok"] = True
    state["consecutive_failures"] = 0
    state["last_failure_warning_count"] = 0

    if not summary.findings:
        ok_count = len(summary.succeeded_urls)
        total_count = len(summary.checked_urls)
        state["last_check_result"] = (
            f"No live Bali Arcade showtimes yet ({ok_count}/{total_count} URLs checked)"
        )
        return

    alerted = set(state.get("alerted_signatures", []))
    new_primary: list[ShowFinding] = []
    new_secondary: list[ShowFinding] = []

    for finding in summary.findings:
        sig = finding.signature()
        if sig not in alerted:
            if finding.is_primary_hall:
                new_primary.append(finding)
            else:
                new_secondary.append(finding)

    # Record descriptive check summary.
    halls_desc = ", ".join(
        f"{f.hall} ({', '.join(f.showtimes) or 'link active'})" for f in summary.findings
    )
    state["last_check_result"] = f"LIVE TICKETS FOUND: {halls_desc}"

    if new_primary:
        for f in new_primary:
            alerted.add(f.signature())
        msg = format_primary_alert(new_primary, is_test=False)
        tg.send_message(msg, disable_notification=False)
        state["alert"] = {
            "active": True,
            "acknowledged": False,
            "is_test": False,
            "last_sent_ts": now_ts,
            "message_text": msg,
            "halls": sorted({f.hall for f in new_primary}),
            "showtimes": [t for f in new_primary for t in f.showtimes],
            "booking_url": new_primary[0].booking_url,
        }

    if new_secondary:
        for f in new_secondary:
            alerted.add(f.signature())
        tg.send_message(format_secondary_alert(new_secondary), disable_notification=False)

    state["alerted_signatures"] = sorted(alerted)


def tick_timers(state: dict[str, Any], tg: TelegramClient, now_ts: float) -> None:
    """Handle 2-minute repeat alerts and optional silent hourly heartbeat."""
    alert = state.get("alert", {})
    if alert.get("active") and not alert.get("acknowledged"):
        last_sent = float(alert.get("last_sent_ts", 0))
        if (now_ts - last_sent) >= REPEAT_ALERT_SECONDS:
            base_text = alert.get("message_text", "")
            if base_text:
                reminder = f"🔁 <b>[2-MIN REMINDER]</b>\n{base_text}"
                tg.send_message(reminder, disable_notification=False)
                alert["last_sent_ts"] = now_ts

    if state.get("heartbeat_enabled", True) and not alert.get("active"):
        last_hb = float(state.get("last_heartbeat_ts", 0))
        if last_hb == 0:
            state["last_heartbeat_ts"] = now_ts
        elif (now_ts - last_hb) >= HEARTBEAT_SECONDS:
            mode = state.get("mode", "5m")
            hb_msg = (
                "💓 <b>Hourly Monitor Heartbeat</b>\n"
                f"Still watching {escape_html(BRANCH_DISPLAY_NAME)} (Hall 3) for {escape_html(MOVIE_DISPLAY_NAME)}.\n"
                f"Mode: <code>{escape_html(mode)}</code> | Total Checks: {state.get('total_checks', 0)}\n"
                f"Latest: {escape_html(state.get('last_check_result', 'OK'))}\n"
                f"🕒 {escape_html(format_bst(now_ts))}"
            )
            tg.send_message(hb_msg, disable_notification=True)
            state["last_heartbeat_ts"] = now_ts


def run_session(
    state: dict[str, Any],
    tg: TelegramClient,
    session_seconds: int = 240,
    scrape_fn: Callable[[], ScrapeSummary] = run_scrape_cycle,
    save_fn: Callable[[dict[str, Any]], None] | None = None,
) -> None:
    """Run the monitoring & Telegram command loop for `session_seconds`."""
    start_mono = time.monotonic()

    while True:
        now_ts = time.time()

        # 1. Poll Telegram commands (short long-poll during continuous session).
        remaining = session_seconds - (time.monotonic() - start_mono)
        poll_timeout = 8 if remaining > 12 else 0
        commands, newest_uid = tg.get_commands(
            int(state.get("last_update_id", 0)),
            timeout=poll_timeout,
        )
        if newest_uid > int(state.get("last_update_id", 0)):
            state["last_update_id"] = newest_uid

        now_ts = time.time()
        force_check = False
        for cmd in commands:
            if handle_command(cmd, state, tg, now_ts):
                force_check = True

        # 2. Check whether a scrape cycle is due based on active mode (5m or 1m).
        mode = state.get("mode", "5m")
        interval = MODE_INTERVALS.get(mode, 300)
        last_check = float(state.get("last_check_ts", 0))
        if force_check or last_check == 0 or (now_ts - last_check) >= interval:
            summary = scrape_fn()
            process_scrape_summary(summary, state, tg, time.time())
            if save_fn is not None:
                save_fn(state)

        # 3. Process 2-minute repeat alert and silent hourly heartbeat.
        tick_timers(state, tg, time.time())
        if save_fn is not None and commands:
            save_fn(state)

        elapsed = time.monotonic() - start_mono
        if session_seconds <= 0 or elapsed >= session_seconds:
            break

        time.sleep(min(2.0, max(0.2, session_seconds - elapsed)))
