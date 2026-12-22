# Telegram bot — commands, access, AI chat, briefing

_Written 2026-12-12 (D-017, D-018, D-019). Code: `soren/telegram/`._

Soren's bot is **private and read-only**. It answers questions from Soren's own database
and can never change a forecast, a result or a score.

## Who can use it

- Only Telegram user ids listed in the GitHub secret `TELEGRAM_ALLOWED_USER_IDS` (numbers
  separated by commas), and only in a private chat with the bot.
- Anyone else gets one reply, once ever: "This is a private bot. Your Telegram user id
  is …". No forecasts, no data. Group chats are ignored.
- To add someone: they message the bot, it tells them their id, and the owner adds that
  number to the secret.

## Commands (no AI, always available)

| Command | Answer |
|---|---|
| `/today` | The next match day, one line per match with Soren's favourite in bold (🔥 strong favourite, ⚖️ models split), plus the surest call and the most open match (D-026 layout) |
| `/match` | The next matches as tappable shortcuts (`/m1`, `/m2`...) that open each match's full card |
| `/match <team>` | Accepts nicknames from the team list ("Man City", "Spurs", "Wolves"). That team's full card: one-line take, chance bars, expected goals and goal markets, Polymarket price, the other models; and the last result |
| `/week` | Roundup of the last 7 days: how often Soren's favourite won, best call, worst miss, Polymarket's favourites on the same matches, the current run (D-026) |
| `/record` | How often Soren's favourite has won in live matches, the current run and the last 10 calls (D-025, D-026) |
| `/paper <team> win <dollars>` | Opens a **paper** position (D-028), e.g. `/paper Arsenal win 10`, or `/paper Arsenal draw 5` for a draw in Arsenal's next match. $1 to $100. Entry price: Polymarket's best ask, read when the command arrives (or a stored price under 30 minutes old); otherwise refused. Paper only: no money, no account, nothing placed |
| `/paper` | Open paper positions |
| `/papers` | Every paper position: won or lost, profit or loss at $1 a winning share minus Polymarket's published fee, and whether the entry beat the closing price (about 20 minutes before kick-off). Nothing can be edited or deleted |
| `/performance` | Accuracy of the live forecasts so far (RPS, Brier, log loss) |
| `/status` | The health check, in plain words |
| `/sources` | Where the data comes from, and how many results two sources confirm |
| `/help`, `/start` | The command list and your Telegram user id |

## Typed questions (D-019)

Typed questions, such as "what are Arsenal's chances this weekend?", go to **Bankr's AI
service** (`https://llm.bankr.bot`) when the `BANKR_LLM_KEY` secret is set.

- **What the AI sees:** the question, plus a "facts" text built from Soren's database.
  That text holds the upcoming matches with each model's chances, the recent results,
  the accuracy figures and the status. The AI sees nothing else, and it has no tools or
  web access.
- **What it may do:** only restate those facts. Its instructions forbid calculating or
  inventing numbers, and forbid betting advice.
- **Grounding check (code, not trust):** every number in the AI's answer must appear in
  the facts or the question. If any does not, the answer is thrown away and the plain
  data reply is sent instead, with a note. This catches invented numbers; it cannot
  prove that every sentence is right.
- **Spend cap:** **$5 per UTC day** (repository variable `SOREN_AI_DAILY_CAP_USD`), plus
  200 calls a day.
  - Every call is logged in `soren.ai_usage` with an estimated cost.
  - The estimate uses deliberately high prices: $5 per million tokens in, $25 per million
    out. That is above Claude Haiku's list price, so the real spend should be lower.
  - No call is made that could take the day over the cap.
  - At the cap, typed questions get the plain data reply until midnight UTC.
- **Model:** `claude-haiku-5-5` by default. To change it, set the repository variable
  `SOREN_CHAT_MODEL`. If a bigger model is chosen, raise the price settings to its real
  prices, or the cap will under-count.
- **Without the key:** typed questions get the closest plain-data reply. For example, a
  team's name gives that team's match.
- **Privacy:** the question and Soren's numbers are sent to Bankr. Don't type anything
  private.
- **Only the AI key is used.** Bankr's trading and wallet API is never used. Soren has no
  trading, wagering or wallet functions.

## How it runs

- **Replies, always-on mode (D-027):** a free Render web service (`render.yaml`,
  `soren telegram serve`) receives each message from Telegram (a webhook) and replies
  within seconds. Telegram must send the secret `TELEGRAM_WEBHOOK_SECRET` with each
  message, or it is refused unread. `/health` says "ok"; a cron-job.org timer opens it
  every 10 minutes so the free service does not fall asleep (it sleeps after 15
  idle minutes and then takes about a minute to wake).
- **Replies, fallback mode:** without the Render service, the `telegram-poll` workflow
  starts every 10 minutes and listens for 8 minutes; a message in the gap waits for the
  next start. GitHub sometimes starts scheduled runs late or skips them. While the
  webhook is on, `telegram-poll` skips fetching messages and only sends alerts.
- **No double replies:** each message is recorded before it is answered.
- **Not stored:** the text of your messages is never stored, only its length and how it
  was handled. Run logs show counts only.
- **Daily briefing:** sent by `sync-current` (every 3 hours, D-018) on its first run after
  06:00 UTC, once per day per allowed user. The database refuses a second one.
  - It lists today's matches (layout above) and yesterday's results, each marked ✅ or
    ❌ for whether Soren's favourite won, and the running record (D-025).
  - On a day with nothing to report it is skipped.
  - Briefings are on only when the repository variable `TELEGRAM_ENABLED` is `1`.
- **Pre-match note and verdict (D-025):** the 10-minute `telegram-poll` run sends a note
  about 1 hour before each kick-off and a verdict after each result is recorded (within
  6 hours of it), once per user and match (enforced by the database, migration 0008).
  Same `TELEGRAM_ENABLED` switch.
- **Identity (D-025):** Soren speaks as a calm, honest analyst: numbers first, says how
  sure the models are, admits misses, never tips. Messages use Telegram HTML; every name
  and AI sentence is escaped. The AI only words answers; numbers still come from data.
- **Soul (D-026):** `soren/soul/` holds Soren's identity, style and example answers,
  loaded into the AI instructions between two copies of the rules (rules win). Each
  match card opens with a one-line take ("Arsenal clear favourites. Models agree.")
  worded by fixed rules from the numbers. The AI's facts include the 7-day roundup, so
  "how did last week go?" is answered.
  - Telegram only lets a bot message someone who has messaged it first, so send `/start`
    once.
- **Team news, rest days, record (D-029):** `/match` cards and pre-match notes show
  regular players listed by FPL as out, suspended or doubtful (information only, not in
  the numbers) and days since each team's last league match (cups and Europe not
  counted). `/record` states that every call counts and none can be deleted.
- **Health:** once the bot has run, `soren health` fails if it has not polled successfully
  for 3 hours.

## Setup (owner)

1. GitHub secrets: `TELEGRAM_BOT_TOKEN` (from BotFather), `TELEGRAM_ALLOWED_USER_IDS`,
   and optionally `BANKR_LLM_KEY` (Bankr LLM key, starts `bk_`).
2. Run the `db-migrate` workflow once, to create the bot's tables (migration `0004`).
3. Message the bot `/start`.
4. Optional: set the repository variable `TELEGRAM_ENABLED` to `1` for daily briefings.

### Always-on mode on Render (D-027)

1. Sign in at render.com with GitHub (free plan, no card).
2. New → Blueprint → choose the `soren` repository. Render reads `render.yaml`.
3. Type the four secrets into Render's form: `TELEGRAM_BOT_TOKEN`,
   `TELEGRAM_ALLOWED_USER_IDS`, `DATABASE_URL` (the same values as the GitHub secrets)
   and `BANKR_LLM_KEY`. `TELEGRAM_WEBHOOK_SECRET` is generated by Render.
4. Wait for "Live". On start the service registers itself with Telegram.
5. cron-job.org: a new job opening `https://<service>.onrender.com/health` every 10
   minutes (keep-awake).
6. Check with the `telegram-webhook` workflow, action `info`.

## Turning it off

- **AI only:** delete the `BANKR_LLM_KEY` secret, or set `SOREN_AI_DAILY_CAP_USD` to `0`.
- **Briefings:** set `TELEGRAM_ENABLED` to `0`.
- **Always-on mode only:** run the `telegram-webhook` workflow with `delete`, then
  suspend the Render service. Replies go back to the 10-minute job.
- **Whole bot:** suspend the Render service and disable the `telegram-poll` workflow (Actions → telegram-poll → ⋯ →
  Disable workflow), or delete the `TELEGRAM_BOT_TOKEN` secret.
