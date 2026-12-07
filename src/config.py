"""Configuration constants and matching rules for the Star Cineplex monitor."""

from __future__ import annotations

import re
from datetime import timedelta, timezone

TARGET_URLS: tuple[str, ...] = (
    "https://starcineplex.com/showtimes",
    "https://www.cineplexbd.com/show-time",
    "https://ticket.cineplexbd.com/",
    "https://www.starcineplex.com/",
)

DEFAULT_BOOKING_URL = "https://ticket.cineplexbd.com/"
MOVIE_DISPLAY_NAME = "Avengers: Doomsday"
BRANCH_DISPLAY_NAME = "Star Cineplex — Bali Arcade, Chattogram"

# Flexible movie title match across case and punctuation variations.
MOVIE_REGEX = re.compile(
    r"\bavengers\b[\s:\-–—'\".,/]*\bdoomsday\b",
    re.IGNORECASE,
)

# Target branch & city identifiers.
BALI_ARCADE_REGEX = re.compile(
    r"\b(?:bali\s*arcade|chattogram|chittagong)\b",
    re.IGNORECASE,
)

# Other Star Cineplex branches to prevent false positives from cross-branch blocks.
OTHER_BRANCH_REGEX = re.compile(
    r"\b(?:bashundhara(?:\s*city)?|shimanto\s*shambhar|sks\s*tower|"
    r"sony\s*square|military\s*museum|bangabandhu\s*military\s*museum|"
    r"rajshahi|hi-?tech\s*park|centerpoint|uttara|mohakhali|mirpur|"
    r"dhanmondi|panthapath)\b",
    re.IGNORECASE,
)

# Upcoming / non-bookable section indicators.
UPCOMING_REGEX = re.compile(
    r"\b(?:upcoming(?:\s+movies?)?|coming\s+soon|next\s+attraction|"
    r"releasing\s+soon|in\s+theaters?\s+soon|notify\s+me|watch\s+trailer)\b",
    re.IGNORECASE,
)

# Showtime clock patterns (12-hour with AM/PM or 24-hour HH:MM).
TIME_REGEX = re.compile(
    r"\b(?:1[0-2]|0?[1-9]):[0-5]\d\s*(?:AM|PM)\b|\b(?:1[0-9]|2[0-3]):[0-5]\d\b",
    re.IGNORECASE,
)

# Active booking button/link labels.
BOOKING_ACTION_REGEX = re.compile(
    r"\b(?:buy\s*tickets?|book\s*(?:now|tickets?)|get\s*tickets?|"
    r"select\s*seats?|purchase(?:\s*tickets?)?|reserve\s*seats?)\b",
    re.IGNORECASE,
)

BOOKING_HREF_REGEX = re.compile(
    r"(?:ticket\.cineplexbd\.com|/book|/booking|/seat|/checkout|/buy|/show-?time)",
    re.IGNORECASE,
)

DISABLED_LABEL_REGEX = re.compile(
    r"\b(?:sold\s*out|house\s*full|closed|unavailable|coming\s*soon|upcoming)\b",
    re.IGNORECASE,
)

DATE_REGEX = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,?\s*\d{4})?|"
    r"\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?:,?\s*\d{4})?|"
    r"today|tomorrow)\b",
    re.IGNORECASE,
)

HALL_3_REGEX = re.compile(
    r"\b(?:hall|screen|theatre|theater|auditorium)\s*[-:#]?\s*(?:0?3|three)\b",
    re.IGNORECASE,
)
HALL_1_REGEX = re.compile(
    r"\b(?:hall|screen|theatre|theater|auditorium)\s*[-:#]?\s*(?:0?1|one)\b",
    re.IGNORECASE,
)
HALL_2_REGEX = re.compile(
    r"\b(?:hall|screen|theatre|theater|auditorium)\s*[-:#]?\s*(?:0?2|two)\b",
    re.IGNORECASE,
)
ANY_HALL_REGEX = re.compile(
    r"\b(?:hall|screen|theatre|theater|auditorium)\s*[-:#]?\s*([A-Za-z0-9]+)\b",
    re.IGNORECASE,
)

BST_TZ = timezone(timedelta(hours=6), name="BST")

MODE_INTERVALS: dict[str, int] = {
    "5m": 300,
    "1m": 60,
}

REPEAT_ALERT_SECONDS = 120
HEARTBEAT_SECONDS = 3600
FAILURE_WARNING_THRESHOLD = 5
