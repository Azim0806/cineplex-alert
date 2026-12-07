"""Web and API scraper for Star Cineplex Bangladesh (Bali Arcade, Chattogram)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

from src.config import (
    ANY_HALL_REGEX,
    BALI_ARCADE_REGEX,
    BOOKING_ACTION_REGEX,
    BOOKING_HREF_REGEX,
    DATE_REGEX,
    DEFAULT_BOOKING_URL,
    DISABLED_LABEL_REGEX,
    HALL_1_REGEX,
    HALL_2_REGEX,
    HALL_3_REGEX,
    MOVIE_DISPLAY_NAME,
    MOVIE_REGEX,
    OTHER_BRANCH_REGEX,
    TARGET_URLS,
    TIME_REGEX,
    UPCOMING_REGEX,
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


@dataclass(frozen=True)
class ShowFinding:
    """Represents a verified live bookable showtime group for Bali Arcade."""

    movie: str
    branch: str
    hall: str
    is_primary_hall: bool
    showtimes: tuple[str, ...]
    dates: tuple[str, ...]
    booking_url: str
    source_url: str

    def signature(self) -> str:
        """Stable identifier used to deduplicate alerts while catching new drops."""
        times_part = ",".join(self.showtimes) if self.showtimes else "booking-open"
        dates_part = ",".join(self.dates) if self.dates else "any-date"
        return f"{self.hall.lower()}|{dates_part.lower()}|{times_part.lower()}"


@dataclass
class ScrapeSummary:
    """Aggregated result across all configured Star Cineplex URLs."""

    checked_urls: list[str] = field(default_factory=list)
    succeeded_urls: list[str] = field(default_factory=list)
    failed_urls: dict[str, str] = field(default_factory=dict)
    findings: list[ShowFinding] = field(default_factory=list)

    @property
    def all_failed(self) -> bool:
        return len(self.checked_urls) > 0 and len(self.succeeded_urls) == 0


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _normalize_time(token: str) -> str:
    cleaned = _clean_text(token).upper()
    return re.sub(r"\s*(AM|PM)$", r" \1", cleaned)


def _extract_times(text: str) -> tuple[str, ...]:
    seen: list[str] = []
    for match in TIME_REGEX.finditer(text):
        norm = _normalize_time(match.group(0))
        if norm not in seen:
            seen.append(norm)
    return tuple(seen)


def _extract_dates(text: str) -> tuple[str, ...]:
    seen: list[str] = []
    for match in DATE_REGEX.finditer(text):
        val = _clean_text(match.group(0))
        if val not in seen:
            seen.append(val)
    return tuple(seen[:4])


def _classify_hall(text: str) -> tuple[str, bool]:
    """Return (normalized_hall_label, is_primary_hall_3)."""
    if HALL_3_REGEX.search(text):
        return "Hall 3", True
    if HALL_1_REGEX.search(text):
        return "Hall 1", False
    if HALL_2_REGEX.search(text):
        return "Hall 2", False
    match = ANY_HALL_REGEX.search(text)
    if match:
        return f"Hall {match.group(1).upper()}", False
    return "Unspecified Hall", False


def _is_upcoming_element(tag: Tag) -> bool:
    """Check whether a tag or its direct attributes/heading denote Upcoming Movies."""
    attr_blob = " ".join(
        [
            str(tag.get("id") or ""),
            " ".join(tag.get("class") or []),
            str(tag.get("data-section") or ""),
            str(tag.get("aria-label") or ""),
        ]
    )
    if UPCOMING_REGEX.search(attr_blob):
        return True
    heading = tag.find(["h1", "h2", "h3", "h4", "summary"])
    if heading and UPCOMING_REGEX.search(_clean_text(heading.get_text(" ", strip=True))):
        return True
    return False


def _has_upcoming_ancestor(tag: Tag) -> bool:
    current: Tag | None = tag
    while current is not None and current.name not in ("[document]", "body", "html"):
        if _is_upcoming_element(current):
            return True
        current = current.parent if isinstance(current.parent, Tag) else None
    return False


def _extract_booking_links(container: Tag, base_url: str) -> tuple[list[str], bool]:
    """Return (active_booking_urls, has_active_booking_control)."""
    urls: list[str] = []
    has_active_control = False

    for el in container.find_all(["a", "button"]):
        if el.has_attr("disabled") or el.get("aria-disabled") == "true":
            continue
        classes = " ".join(el.get("class") or [])
        if "disabled" in classes.lower():
            continue

        label = _clean_text(el.get_text(" ", strip=True))
        href = (el.get("href") or "").strip()

        if DISABLED_LABEL_REGEX.search(label) or UPCOMING_REGEX.search(label):
            continue

        is_booking_label = bool(BOOKING_ACTION_REGEX.search(label))
        is_booking_href = bool(href and BOOKING_HREF_REGEX.search(href))
        is_time_button = bool(TIME_REGEX.search(label))

        if is_booking_label or is_booking_href or is_time_button:
            has_active_control = True
            if href and not href.startswith(("#", "javascript:")):
                full_url = urljoin(base_url, href)
                if full_url not in urls:
                    urls.append(full_url)

    return urls, has_active_control


def _find_branch_scoped_blocks(card: Tag, active_branch: str | None) -> list[Tag]:
    """Isolate Bali Arcade sub-blocks inside a multi-branch movie card."""
    card_text = _clean_text(card.get_text(" ", strip=True))
    has_bali = bool(BALI_ARCADE_REGEX.search(card_text))
    has_other = bool(OTHER_BRANCH_REGEX.search(card_text))

    if has_bali and not has_other:
        return [card]

    if has_bali and has_other:
        # Look for inner rows/divs specific to Bali Arcade without other branches.
        scoped: list[Tag] = []
        for sub in card.find_all(["div", "section", "li", "tr", "article"]):
            sub_text = _clean_text(sub.get_text(" ", strip=True))
            if not sub_text or len(sub_text) > 1500:
                continue
            if BALI_ARCADE_REGEX.search(sub_text) and not OTHER_BRANCH_REGEX.search(sub_text):
                # Prefer leaf-most container that still has times or booking controls.
                has_deeper = any(
                    BALI_ARCADE_REGEX.search(_clean_text(child.get_text(" ", strip=True)))
                    and not OTHER_BRANCH_REGEX.search(_clean_text(child.get_text(" ", strip=True)))
                    and (
                        TIME_REGEX.search(_clean_text(child.get_text(" ", strip=True)))
                        or BOOKING_ACTION_REGEX.search(_clean_text(child.get_text(" ", strip=True)))
                    )
                    for child in sub.find_all(["div", "section", "li", "tr"])
                )
                if not has_deeper:
                    scoped.append(sub)
        return scoped

    # Neither explicitly named inside card: inherit only if the page itself is
    # actively filtered to Bali Arcade and card does not mention another branch.
    if active_branch and BALI_ARCADE_REGEX.search(active_branch) and not has_other:
        return [card]

    return []


def _split_by_hall_blocks(block: Tag, base_url: str, source_url: str, fallback_dates: tuple[str, ...]) -> list[ShowFinding]:
    """Split a Bali Arcade block by hall if multiple halls appear inside it."""
    block_text = _clean_text(block.get_text(" ", strip=True))
    if not block_text:
        return []

    # Check if sub-elements explicitly separate halls (e.g. Hall 1 vs Hall 3).
    hall_sub_blocks: list[Tag] = []
    for sub in block.find_all(["div", "li", "tr", "p", "section"]):
        sub_text = _clean_text(sub.get_text(" ", strip=True))
        if not sub_text or len(sub_text) > 800:
            continue
        if (HALL_1_REGEX.search(sub_text) or HALL_2_REGEX.search(sub_text) or HALL_3_REGEX.search(sub_text)):
            # Only collect sub-blocks that contain exactly one hall designation.
            hall_hits = sum(
                1
                for rx in (HALL_1_REGEX, HALL_2_REGEX, HALL_3_REGEX)
                if rx.search(sub_text)
            )
            if hall_hits == 1 and (TIME_REGEX.search(sub_text) or BOOKING_ACTION_REGEX.search(sub_text)):
                # Avoid nested duplicates if a parent hall block already matches.
                if not any(sub in parent.descendants for parent in hall_sub_blocks):
                    hall_sub_blocks.append(sub)

    targets = hall_sub_blocks if hall_sub_blocks else [block]
    findings: list[ShowFinding] = []

    for target in targets:
        text = _clean_text(target.get_text(" ", strip=True))
        times = _extract_times(text)
        dates = _extract_dates(text) or fallback_dates
        urls, has_booking_control = _extract_booking_links(target, base_url)
        if not urls:
            # Inherit card-level booking link if hall sub-block only held times.
            urls, parent_control = _extract_booking_links(block, base_url)
            has_booking_control = has_booking_control or parent_control

        # Strict live-ticket guard: require actual showtimes OR active booking control.
        if not times and not has_booking_control:
            continue
        if UPCOMING_REGEX.search(text) and not times and not has_booking_control:
            continue

        hall_name, is_primary = _classify_hall(text)
        booking_url = urls[0] if urls else source_url or DEFAULT_BOOKING_URL
        findings.append(
            ShowFinding(
                movie=MOVIE_DISPLAY_NAME,
                branch="Bali Arcade, Chattogram",
                hall=hall_name,
                is_primary_hall=is_primary,
                showtimes=times,
                dates=dates,
                booking_url=booking_url,
                source_url=source_url,
            )
        )

    return findings


def analyze_html(
    html: str,
    source_url: str,
    active_branch: str | None = None,
    active_date: str | None = None,
) -> list[ShowFinding]:
    """Parse HTML for live Avengers: Doomsday tickets at Bali Arcade."""
    if not html or not MOVIE_REGEX.search(html):
        return []

    soup = BeautifulSoup(html, "html.parser")
    for noise_tag in soup.find_all(["script", "style", "noscript", "header", "nav", "footer"]):
        noise_tag.decompose()

    # Detect page-level branch banner/selected option if caller did not pass one.
    if not active_branch:
        selected_opt = soup.select_one("select option[selected], .branch-active, .active-branch")
        if selected_opt:
            opt_text = _clean_text(selected_opt.get_text(" ", strip=True))
            if BALI_ARCADE_REGEX.search(opt_text):
                active_branch = opt_text

    fallback_dates = (active_date,) if active_date else ()

    # Locate candidate movie containers by finding text nodes matching MOVIE_REGEX.
    candidate_cards: list[Tag] = []
    seen_ids: set[int] = set()

    for text_node in soup.find_all(string=MOVIE_REGEX):
        parent = text_node.parent if isinstance(text_node.parent, Tag) else None
        if parent is None or _has_upcoming_ancestor(parent):
            continue

        # Walk up to find an enclosing movie card (bounded to avoid body-wide bleed).
        chosen: Tag | None = None
        curr: Tag | None = parent
        for _ in range(5):
            if curr is None or curr.name in ("body", "html", "[document]"):
                break
            curr_text = _clean_text(curr.get_text(" ", strip=True))
            if len(curr_text) > 3500:
                break
            chosen = curr
            if (
                TIME_REGEX.search(curr_text)
                or BOOKING_ACTION_REGEX.search(curr_text)
                or BALI_ARCADE_REGEX.search(curr_text)
            ):
                # Keep walking one more level if a branch label sits at parent card level.
                if BALI_ARCADE_REGEX.search(curr_text) or active_branch:
                    break
            curr = curr.parent if isinstance(curr.parent, Tag) else None

        if chosen is not None and id(chosen) not in seen_ids:
            # Skip if this candidate sits inside another already-captured card.
            if not any(chosen in c.descendants for c in candidate_cards):
                seen_ids.add(id(chosen))
                candidate_cards.append(chosen)

    all_findings: list[ShowFinding] = []
    for card in candidate_cards:
        if _has_upcoming_ancestor(card):
            continue

        # Also check immediate preceding sibling/heading for Layout C (branch section header).
        inferred_branch = active_branch
        if not inferred_branch:
            ancestor = card.parent if isinstance(card.parent, Tag) else None
            for _ in range(3):
                if ancestor is None or ancestor.name in ("body", "html"):
                    break
                heading = ancestor.find(["h1", "h2", "h3", "h4"])
                if heading:
                    h_text = _clean_text(heading.get_text(" ", strip=True))
                    if BALI_ARCADE_REGEX.search(h_text) and not OTHER_BRANCH_REGEX.search(h_text):
                        inferred_branch = h_text
                        break
                    if OTHER_BRANCH_REGEX.search(h_text):
                        break
                ancestor = ancestor.parent if isinstance(ancestor.parent, Tag) else None

        scoped_blocks = _find_branch_scoped_blocks(card, inferred_branch)
        for block in scoped_blocks:
            all_findings.extend(_split_by_hall_blocks(block, source_url, source_url, fallback_dates))

    return _deduplicate_findings(all_findings)


def analyze_json_payload(payload: Any, source_url: str) -> list[ShowFinding]:
    """Recursively inspect intercepted JSON API payloads for Bali Arcade showtimes."""
    findings: list[ShowFinding] = []

    def _walk(node: Any, inherited_movie: str = "", inherited_branch: str = "") -> None:
        if isinstance(node, list):
            for item in node:
                _walk(item, inherited_movie, inherited_branch)
            return
        if not isinstance(node, dict):
            return

        # Extract candidate fields on this JSON object.
        flat_parts: list[str] = []
        movie_val = inherited_movie
        branch_val = inherited_branch
        hall_val = ""
        booking_url = ""
        is_upcoming_flag = False
        times_found: list[str] = []
        dates_found: list[str] = []

        for key, val in node.items():
            k_low = str(key).lower()
            if isinstance(val, (str, int, float, bool)):
                s_val = str(val)
                flat_parts.append(s_val)
                if k_low in ("is_upcoming", "upcoming", "coming_soon") and str(val).lower() in ("true", "1", "yes"):
                    is_upcoming_flag = True
                if any(tok in k_low for tok in ("status", "category", "type", "section")) and UPCOMING_REGEX.search(s_val):
                    is_upcoming_flag = True
                if MOVIE_REGEX.search(s_val):
                    movie_val = s_val
                if BALI_ARCADE_REGEX.search(s_val):
                    branch_val = s_val
                elif OTHER_BRANCH_REGEX.search(s_val) and any(
                    tok in k_low for tok in ("branch", "theatre", "theater", "cinema", "location", "venue", "name")
                ):
                    branch_val = s_val
                if any(tok in k_low for tok in ("hall", "screen", "auditorium")):
                    hall_val = f"Hall {s_val}" if s_val.isdigit() else s_val
                if any(tok in k_low for tok in ("book", "ticket", "checkout", "seat")) and s_val.startswith(("http", "/")):
                    if not UPCOMING_REGEX.search(s_val):
                        booking_url = urljoin(source_url, s_val)
                elif any(tok in k_low for tok in ("url", "link", "href")) and s_val.startswith(("http", "/")):
                    if BOOKING_HREF_REGEX.search(s_val) and not UPCOMING_REGEX.search(s_val):
                        booking_url = urljoin(source_url, s_val)
                if any(tok in k_low for tok in ("time", "showtime", "slot", "start")):
                    times_found.extend(_extract_times(s_val))
                if any(tok in k_low for tok in ("date", "day")):
                    dates_found.extend(_extract_dates(s_val))

        combined_text = " ".join(flat_parts)
        if is_upcoming_flag and not times_found:
            return

        if (
            movie_val
            and MOVIE_REGEX.search(movie_val)
            and branch_val
            and BALI_ARCADE_REGEX.search(branch_val)
            and not OTHER_BRANCH_REGEX.search(branch_val)
        ):
            times = tuple(dict.fromkeys(times_found or _extract_times(combined_text)))
            if times or booking_url:
                hall_source = hall_val or combined_text
                hall_name, is_primary = _classify_hall(hall_source)
                findings.append(
                    ShowFinding(
                        movie=MOVIE_DISPLAY_NAME,
                        branch="Bali Arcade, Chattogram",
                        hall=hall_name,
                        is_primary_hall=is_primary,
                        showtimes=times,
                        dates=tuple(dict.fromkeys(dates_found)),
                        booking_url=booking_url or source_url or DEFAULT_BOOKING_URL,
                        source_url=source_url,
                    )
                )

        for val in node.values():
            if isinstance(val, (dict, list)):
                _walk(val, movie_val, branch_val)

    _walk(payload)
    return _deduplicate_findings(findings)


def _deduplicate_findings(items: list[ShowFinding]) -> list[ShowFinding]:
    merged: dict[str, ShowFinding] = {}
    for item in items:
        key = item.signature()
        if key not in merged:
            merged[key] = item
    # Sort Hall 3 first, then others.
    return sorted(merged.values(), key=lambda f: (not f.is_primary_hall, f.hall, f.showtimes))


def _scrape_url_playwright(url: str, timeout_ms: int = 30000) -> tuple[list[ShowFinding], str | None]:
    """Render URL in headless Chromium, probe Bali Arcade selectors, and intercept JSON."""
    from playwright.sync_api import sync_playwright  # Imported lazily for fast testability.

    intercepted_json: list[Any] = []
    findings: list[ShowFinding] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            context = browser.new_context(
                user_agent=USER_AGENT,
                locale="en-US",
                timezone_id="Asia/Dhaka",
                viewport={"width": 1366, "height": 900},
            )
            page = context.new_page()

            def _on_response(response: Any) -> None:
                try:
                    ctype = (response.headers or {}).get("content-type", "")
                    if "json" in ctype.lower() and response.status < 400:
                        data = response.json()
                        intercepted_json.append(data)
                except Exception:
                    pass

            page.on("response", _on_response)

            resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if resp is not None and resp.status >= 400:
                return [], f"HTTP {resp.status}"

            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                page.wait_for_timeout(2500)

            # First pass on initial rendered DOM.
            findings.extend(analyze_html(page.content(), source_url=url))

            # Try selecting "Bali Arcade" / "Chattogram" in <select> dropdowns.
            active_branch: str | None = None
            select_count = page.locator("select").count()
            for idx in range(min(select_count, 8)):
                sel = page.locator("select").nth(idx)
                try:
                    options = sel.locator("option").all_inner_texts()
                    for opt_idx, opt_text in enumerate(options):
                        if BALI_ARCADE_REGEX.search(opt_text):
                            sel.select_option(index=opt_idx)
                            active_branch = _clean_text(opt_text)
                            page.wait_for_timeout(1800)
                            findings.extend(
                                analyze_html(
                                    page.content(),
                                    source_url=url,
                                    active_branch=active_branch,
                                )
                            )
                            break
                except Exception:
                    continue

            # Try clicking buttons/tabs/links mentioning Bali Arcade or Chattogram.
            try:
                branch_loc = page.locator(
                    "button, a, [role='tab'], [role='button'], li, label"
                ).filter(has_text=BALI_ARCADE_REGEX)
                count = min(branch_loc.count(), 4)
                for idx in range(count):
                    el = branch_loc.nth(idx)
                    if el.is_visible():
                        el_text = _clean_text(el.inner_text())
                        if len(el_text) <= 80:
                            el.click(timeout=3000)
                            active_branch = el_text
                            page.wait_for_timeout(1800)
                            findings.extend(
                                analyze_html(
                                    page.content(),
                                    source_url=url,
                                    active_branch=active_branch,
                                )
                            )
            except Exception:
                pass

            for payload in intercepted_json:
                findings.extend(analyze_json_payload(payload, source_url=url))

        finally:
            browser.close()

    return _deduplicate_findings(findings), None


def _scrape_url_requests(url: str, timeout_s: int = 20) -> tuple[list[ShowFinding], str | None]:
    """Static HTTP fallback if headless browser fails."""
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            timeout=timeout_s,
        )
        if resp.status_code >= 400:
            return [], f"HTTP {resp.status_code}"
        ctype = resp.headers.get("content-type", "").lower()
        if "json" in ctype:
            return analyze_json_payload(resp.json(), source_url=url), None
        return analyze_html(resp.text, source_url=url), None
    except Exception as exc:
        return [], str(exc)


def run_scrape_cycle(urls: tuple[str, ...] = TARGET_URLS) -> ScrapeSummary:
    """Scrape all target URLs using Playwright with static HTTP fallback."""
    summary = ScrapeSummary(checked_urls=list(urls))
    all_findings: list[ShowFinding] = []

    for url in urls:
        pw_err: str | None = None
        try:
            findings, pw_err = _scrape_url_playwright(url)
        except Exception as exc:
            findings, pw_err = [], str(exc)

        if pw_err is None:
            summary.succeeded_urls.append(url)
            all_findings.extend(findings)
            continue

        # Fallback to static HTTP check.
        req_findings, req_err = _scrape_url_requests(url)
        if req_err is None:
            summary.succeeded_urls.append(url)
            all_findings.extend(req_findings)
        else:
            summary.failed_urls[url] = f"Playwright: {pw_err} | HTTP: {req_err}"

    summary.findings = _deduplicate_findings(all_findings)
    return summary
