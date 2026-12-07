"""Unit tests for scraper false-alarm avoidance, hall routing, and Telegram bot logic."""

from __future__ import annotations

import copy
import unittest

from src.bot_runner import (
    build_status_message,
    handle_command,
    process_scrape_summary,
    tick_timers,
)
from src.scraper import ScrapeSummary, ShowFinding, analyze_html, analyze_json_payload
from src.state_store import DEFAULT_STATE, format_bst
from src.telegram_client import TelegramCommand


class FakeTelegramClient:
    """In-memory mock Telegram client for testing alerts and commands."""

    def __init__(self, chat_id: str = "123456789") -> None:
        self.chat_id = chat_id
        self.sent: list[dict[str, object]] = []

    def send_message(self, text: str, disable_notification: bool = False) -> bool:
        self.sent.append({"text": text, "silent": disable_notification})
        return True


class ScraperTests(unittest.TestCase):
    def test_ignores_upcoming_movies_even_when_bali_arcade_mentioned(self) -> None:
        html = """
        <html>
          <body>
            <footer>Branches: Bashundhara City | Bali Arcade, Chattogram</footer>
            <section id="upcoming-movies">
              <h2>Upcoming Movies</h2>
              <div class="movie-card">
                <h3>Avengers: Doomsday</h3>
                <p>Coming Soon to Star Cineplex Bali Arcade, Chattogram</p>
                <a href="/trailer">Watch Trailer</a>
              </div>
            </section>
          </body>
        </html>
        """
        findings = analyze_html(html, "https://www.cineplexbd.com/show-time")
        self.assertEqual(findings, [])

    def test_ignores_other_branches_with_live_showtimes(self) -> None:
        html = """
        <div class="movie-card">
          <h3>AVENGERS - DOOMSDAY</h3>
          <div class="branch-row">
            <h4>Bashundhara City</h4>
            <span>Hall 3: 11:00 AM, 3:00 PM</span>
            <a href="https://ticket.cineplexbd.com/book/bash">Buy Ticket</a>
          </div>
          <div class="branch-row">
            <h4>Shimanto Shambhar</h4>
            <span>Hall 1: 4:00 PM</span>
            <a href="https://ticket.cineplexbd.com/book/shim">Buy Ticket</a>
          </div>
        </div>
        """
        findings = analyze_html(html, "https://www.cineplexbd.com/show-time")
        self.assertEqual(findings, [])

    def test_detects_bali_arcade_hall_3_and_flexible_title(self) -> None:
        html = """
        <div class="movie-card">
          <h2>avengers   doomsday</h2>
          <div class="branch-row">
            <h4>Bashundhara City</h4>
            <span>Hall 1: 11:00 AM</span>
            <a href="https://ticket.cineplexbd.com/book/dhaka">Buy Ticket</a>
          </div>
          <div class="branch-row">
            <h4>Bali Arcade, Chattogram</h4>
            <span>Hall 3 — Dec 18, 2026 — 4:00 PM, 7:30 PM</span>
            <a href="https://ticket.cineplexbd.com/book/bali-hall3">Buy Ticket</a>
          </div>
        </div>
        """
        findings = analyze_html(html, "https://www.cineplexbd.com/show-time")
        self.assertEqual(len(findings), 1)
        f = findings[0]
        self.assertEqual(f.hall, "Hall 3")
        self.assertTrue(f.is_primary_hall)
        self.assertEqual(f.showtimes, ("4:00 PM", "7:30 PM"))
        self.assertEqual(f.booking_url, "https://ticket.cineplexbd.com/book/bali-hall3")

    def test_detects_hall_1_and_hall_2_as_secondary_with_active_branch_context(self) -> None:
        html = """
        <div class="schedule-list">
          <div class="movie-item">
            <h3>Avengers: Doomsday</h3>
            <div class="hall-block">Hall 1 — 1:15 PM <a href="/book/h1">Buy Ticket</a></div>
            <div class="hall-block">Hall 2 — 5:00 PM <a href="/book/h2">Buy Ticket</a></div>
          </div>
        </div>
        """
        findings = analyze_html(
            html,
            "https://ticket.cineplexbd.com/",
            active_branch="Bali Arcade, Chattogram",
        )
        self.assertEqual(len(findings), 2)
        self.assertEqual([f.hall for f in findings], ["Hall 1", "Hall 2"])
        self.assertTrue(all(not f.is_primary_hall for f in findings))

    def test_json_payload_ignores_upcoming_and_detects_live_hall_3(self) -> None:
        payload = {
            "upcoming": [
                {
                    "title": "Avengers: Doomsday",
                    "branch": "Bali Arcade",
                    "is_upcoming": True,
                    "url": "/movies/avengers-doomsday",
                }
            ],
            "now_showing": [
                {
                    "movie": "Avengers: Doomsday",
                    "branch": "Bali Arcade, Chattogram",
                    "hall": "3",
                    "date": "2026-12-18",
                    "showtime": "7:45 PM",
                    "booking_url": "/checkout/991",
                }
            ],
        }
        findings = analyze_json_payload(payload, "https://ticket.cineplexbd.com/")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].hall, "Hall 3")
        self.assertTrue(findings[0].is_primary_hall)
        self.assertEqual(findings[0].showtimes, ("7:45 PM",))
        self.assertEqual(findings[0].booking_url, "https://ticket.cineplexbd.com/checkout/991")


class BotRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = copy.deepcopy(DEFAULT_STATE)
        self.tg = FakeTelegramClient()

    def test_mode_switch_status_and_heartbeat_commands(self) -> None:
        handle_command(TelegramCommand(1, "123456789", "/mode 1m"), self.state, self.tg, 1700000000)
        self.assertEqual(self.state["mode"], "1m")

        handle_command(TelegramCommand(2, "123456789", "/heartbeat off"), self.state, self.tg, 1700000010)
        self.assertFalse(self.state["heartbeat_enabled"])

        status = build_status_message(self.state, 1700000020)
        self.assertIn("1m", status)
        self.assertIn("BST (UTC+6)", status)
        self.assertIn("OFF", status)

    def test_test_command_repeat_loop_and_ack(self) -> None:
        t0 = 1700000000.0
        handle_command(TelegramCommand(1, "123456789", "/test"), self.state, self.tg, t0)
        self.assertEqual(len(self.tg.sent), 1)
        self.assertFalse(self.tg.sent[0]["silent"])
        self.assertIn("Hall 3", str(self.tg.sent[0]["text"]))

        # Before 2 minutes: no repeat.
        tick_timers(self.state, self.tg, t0 + 90)
        self.assertEqual(len(self.tg.sent), 1)

        # At 2 minutes: loud repeat fires.
        tick_timers(self.state, self.tg, t0 + 121)
        self.assertEqual(len(self.tg.sent), 2)
        self.assertIn("2-MIN REMINDER", str(self.tg.sent[1]["text"]))

        # /ack stops further repeats without blocking future real tickets.
        handle_command(TelegramCommand(2, "123456789", "/ack"), self.state, self.tg, t0 + 130)
        tick_timers(self.state, self.tg, t0 + 300)
        self.assertEqual(len(self.tg.sent), 3)  # only the /ack confirmation was added
        self.assertEqual(self.state["alerted_signatures"], [])

    def test_secondary_hall_heads_up_then_hall_3_and_new_showtime_after_ack(self) -> None:
        # Step 1: Hall 1 opens first -> secondary heads-up.
        s1 = ScrapeSummary(
            checked_urls=["https://ticket.cineplexbd.com/"],
            succeeded_urls=["https://ticket.cineplexbd.com/"],
            findings=[
                ShowFinding(
                    movie="Avengers: Doomsday",
                    branch="Bali Arcade, Chattogram",
                    hall="Hall 1",
                    is_primary_hall=False,
                    showtimes=("1:00 PM",),
                    dates=("Dec 18",),
                    booking_url="https://ticket.cineplexbd.com/h1",
                    source_url="https://ticket.cineplexbd.com/",
                )
            ],
        )
        process_scrape_summary(s1, self.state, self.tg, 1700000000.0)
        self.assertIn("OTHER HALL HEADS-UP", str(self.tg.sent[0]["text"]))
        self.assertFalse(self.state["alert"]["active"])

        # Step 2: Hall 3 opens -> primary loud alert + repeat enabled.
        s2 = ScrapeSummary(
            checked_urls=["https://ticket.cineplexbd.com/"],
            succeeded_urls=["https://ticket.cineplexbd.com/"],
            findings=[
                s1.findings[0],
                ShowFinding(
                    movie="Avengers: Doomsday",
                    branch="Bali Arcade, Chattogram",
                    hall="Hall 3",
                    is_primary_hall=True,
                    showtimes=("4:00 PM",),
                    dates=("Dec 18",),
                    booking_url="https://ticket.cineplexbd.com/h3",
                    source_url="https://ticket.cineplexbd.com/",
                ),
            ],
        )
        process_scrape_summary(s2, self.state, self.tg, 1700000100.0)
        self.assertIn("HALL 3 TICKETS LIVE", str(self.tg.sent[1]["text"]))
        self.assertTrue(self.state["alert"]["active"])

        # Step 3: User acknowledges Hall 3.
        handle_command(TelegramCommand(5, "123456789", "/ack"), self.state, self.tg, 1700000120.0)
        self.assertFalse(self.state["alert"]["active"])

        # Step 4: New showtime added to Hall 3 later -> alerts again!
        s3 = ScrapeSummary(
            checked_urls=["https://ticket.cineplexbd.com/"],
            succeeded_urls=["https://ticket.cineplexbd.com/"],
            findings=[
                ShowFinding(
                    movie="Avengers: Doomsday",
                    branch="Bali Arcade, Chattogram",
                    hall="Hall 3",
                    is_primary_hall=True,
                    showtimes=("4:00 PM", "8:00 PM"),
                    dates=("Dec 18",),
                    booking_url="https://ticket.cineplexbd.com/h3",
                    source_url="https://ticket.cineplexbd.com/",
                )
            ],
        )
        process_scrape_summary(s3, self.state, self.tg, 1700000500.0)
        self.assertTrue(self.state["alert"]["active"])
        self.assertIn("8:00 PM", str(self.tg.sent[-1]["text"]))

    def test_five_consecutive_failures_triggers_warning(self) -> None:
        fail_summary = ScrapeSummary(
            checked_urls=["https://www.cineplexbd.com/show-time"],
            succeeded_urls=[],
            failed_urls={"https://www.cineplexbd.com/show-time": "HTTP 403"},
        )
        for idx in range(4):
            process_scrape_summary(fail_summary, self.state, self.tg, 1700000000.0 + idx * 60)
        self.assertEqual(len(self.tg.sent), 0)

        process_scrape_summary(fail_summary, self.state, self.tg, 1700000300.0)
        self.assertEqual(len(self.tg.sent), 1)
        self.assertIn("5 Consecutive Failures", str(self.tg.sent[0]["text"]))

    def test_bst_formatting(self) -> None:
        formatted = format_bst(1700000000)
        self.assertIn("BST (UTC+6)", formatted)


if __name__ == "__main__":
    unittest.main()
