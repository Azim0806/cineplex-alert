# Avengers: Doomsday — Star Cineplex (Bali Arcade, Chattogram — Hall 3) Ticket Alert Bot

Zero-cost, card-free, 24/7 cloud ticket monitor hosted on **GitHub Actions** (public repository = unlimited free runner minutes) that watches Star Cineplex Bangladesh for **Avengers: Doomsday** at **Bali Arcade, Chattogram** and sends loud Telegram alerts the moment **Hall 3** tickets go live.

---

## Features

- **Strict Target Filtering**:
  - Matches `Avengers: Doomsday` flexibly across capitalization and punctuation.
  - Filters strictly to **Bali Arcade, Chattogram (Chittagong)** (ignores Dhaka/Rajshahi branches).
  - **Primary Trigger**: **Hall 3** — triggers loud Telegram alert + **2-minute repeat loop** until you reply `/ack`.
  - **Secondary Heads-Up**: **Hall 1 / Hall 2** — sends a clearly labeled `OTHER HALL HEADS-UP (NOT Hall 3)` alert if another hall opens at Bali Arcade first.
- **Zero False Alarms**:
  - Ignores "Upcoming Movies" / "Coming Soon" / trailer listings.
  - Triggers only when live showtimes, selectable dates, or active booking links/buttons appear for Bali Arcade.
- **Handles Static & JavaScript Pages**:
  - Uses headless Chromium (**Playwright**) to render dynamic schedules, click/select Bali Arcade branch selectors, and intercept JSON schedule API responses, with a `requests` HTTP fallback.
- **Remote Telegram Controls (from your phone)**:
  - `/status` — Latest check result, active mode (`5m` or `1m`), total checks run, and timestamp in **BST (UTC+6)**.
  - `/mode 5m` — Standard Mode (check every 5 minutes).
  - `/mode 1m` — Crunch Mode (check every 1 minute).
  - `/ack` — Stop the 2-minute repeating alert (still alerts if new showtimes or halls are added later).
  - `/heartbeat on` / `/heartbeat off` — Toggle silent hourly status confirmations.
  - `/test` — Simulate a live Hall 3 alert to verify the 2-minute repeat loop and `/ack` end-to-end.
- **Persistent State & Failure Alerts**:
  - Commits `state/state.json` back to the repository so mode, alerted showtimes, and `/ack` state survive across runs.
  - Sends a Telegram warning after **5 consecutive scraping failures**.

---

## Browser-Only Setup (No Coding Tools Needed on Your PC)

### Step 1: Create a Public GitHub Repository
1. Sign in to [GitHub](https://github.com) in your browser.
2. Click **+** (top-right) -> **New repository**.
3. Name it e.g. `cineplex-hall3-alert`.
4. Select **Public** (required for unlimited free GitHub Actions minutes with no credit card).
5. Check **Add a README file** and click **Create repository**.

> **Security Note:** Never paste your `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID` into any code file in a public repo. They go strictly into **Encrypted Repository Secrets** in Step 3.

### Step 2: Upload the Project Files via Browser
1. In your new GitHub repo, click **Add file** -> **Upload files**.
2. Drag and drop everything from this project folder (`main.py`, `requirements.txt`, `src/`, `state/`, `.github/`).
   - *Tip:* Make sure the hidden `.github` folder is included! If your browser skips dot-folders during drag-and-drop, click **Add file** -> **Create new file**, type `.github/workflows/ticket_monitor.yml` as the filename, and paste its contents (repeat for `.github/workflows/ci_tests.yml`).
3. Click **Commit changes** directly to `main`.

### Step 3: Add Encrypted Telegram Secrets
1. In your GitHub repo, go to **Settings** -> **Secrets and variables** -> **Actions**.
2. Click **New repository secret**:
   - Name: `TELEGRAM_BOT_TOKEN`
   - Secret: *(paste your bot token from `@BotFather`, e.g. `1234567890:ABCdef...`)*
3. Click **Add secret**, then click **New repository secret** again:
   - Name: `TELEGRAM_CHAT_ID`
   - Secret: *(paste your numeric Telegram Chat ID, e.g. `987654321`)*
4. Click **Add secret**.

### Step 4: Enable Workflow Write Permissions
1. Go to **Settings** -> **Actions** -> **General**.
2. Scroll down to **Workflow permissions**.
3. Select **Read and write permissions** (so the workflow can save `state/state.json` between runs).
4. Click **Save**.

### Step 5: Start & Verify in Browser
1. Open the **Actions** tab in your GitHub repo.
2. If GitHub shows *"Workflows aren't being run on this repository"*, click **I understand my workflows, go ahead and enable them**.
3. Click **Bot Unit Tests** -> **Run workflow** -> **Run workflow** to confirm all unit tests pass green.
4. Click **Star Cineplex Hall 3 Ticket Monitor** -> **Run workflow** -> **Run workflow** to start the first live session immediately.

---

## Live End-to-End Test Procedure (Before Tickets Drop)

1. Open your Telegram chat with your bot and send **`/start`** (note: wait up to ~15 seconds while the active GitHub Actions session polls Telegram).
2. Send **`/status`** — verify you receive a silent status reply showing `Mode: 5m`, total checks run, and BST (`UTC+6`) timestamps.
3. Send **`/mode 1m`** — verify the bot confirms switching to Crunch Mode (`1m`). Wait ~65 seconds and send `/status` again to confirm `Total Checks Run` incremented.
4. Send **`/test`** — you should immediately receive a **loud** Telegram notification:
   `🧪 [TEST SIMULATION] HALL 3 TICKETS LIVE!`
5. **Do not reply yet** — wait **2 minutes**. You should receive a second loud alert prefixed `🔁 [2-MIN REMINDER]`.
6. Reply **`/ack`** — verify the bot confirms the 2-minute repeat stopped and no further reminders arrive.
7. Send **`/mode 5m`** to return to Standard Mode until release week approaches!

---

## How 5m / 1m Checking Works on Free GitHub Actions

- GitHub Actions' minimum `schedule` cron is `*/5 * * * *` (every 5 minutes).
- Each scheduled run stays alive for **240 seconds (4 minutes)**, polling Telegram every ~8 seconds (so commands reply fast) and scraping either **once per 5m run** (`5m` mode) or **every 60 seconds** (`1m` mode).
- **Note on GitHub Cron Jitter:** During heavy global GitHub load (especially top-of-the-hour UTC), GitHub may delay a `*/5 * * * *` trigger by a few minutes. If you want stricter timing right before release night, you can optionally point a free, card-free [cron-job.org](https://cron-job.org) job at GitHub's `workflow_dispatch` API every 5 minutes using a fine-grained GitHub Personal Access Token (`actions:write`).

---

## Zero-Code Browser Alternative (If Minimal Setup Is Preferred)

If you ever want a zero-code fallback without GitHub or Telegram bots:
- **[Visualping](https://visualping.io/)** or **[Distill Web Monitor](https://distill.io/)**: Both offer free, no-card tiers where you highlight the Bali Arcade schedule area of `https://www.cineplexbd.com/show-time` in your browser and receive email/push alerts when text changes.
- **Trade-offs vs. this GitHub Actions bot**: Free no-code tiers typically check much less frequently (e.g., hourly/daily on cloud tiers, or require your PC browser open for 1-minute local checks), cannot filter out "Upcoming Movies" vs. "Hall 3" reliably, and do not support Telegram `/mode 1m`, `/status`, or 2-minute `/ack` repeat alerts.
