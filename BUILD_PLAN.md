# Build plan — private MVP this weekend, then the road to V0.1

_Written 2026-12-12 (Saturday) after the reference study in `research/`. `PLAN.md`
stays the master phase plan. This file is the short-term build order. Nothing here starts
until Dan approves the matching `DECISIONS.md` entry._

## Where we are (as of 2026-12-12 16:30 UTC)
- **Built and running:**
  - data (FPL live, football-data.co.uk confirmation, 17 seasons of history);
  - three models with a walk-forward backtest;
  - live forecasts before kickoff and automatic scoring;
  - health checks and alerts;
  - weekly verified backups.
- **Missing for a usable private MVP:** a way for Dan to *see* forecasts without opening
  GitHub, i.e. Telegram.

## Principle for the weekend
**Smallest thing that works end to end, with no new risks.**
- No LLM.
- No new paid service.
- No new data source.
- No change to the models.
- The bot only reads what the database already holds.

## MVP scope — D-017 (proposed)
A private, read-only Telegram bot.

| Item | Detail |
|---|---|
| Commands | `/today` (next 48 h: home/draw/away % per model, kickoff time), `/match <team>`, `/performance` (live scorecard: matches scored, RPS/Brier vs baseline, with sample size), `/status` (last sync, health), `/sources`, `/help` |
| Briefing | After the 07:17 UTC run: today's forecasts and yesterday's scored results. Sent once (logged in the DB so it is never sent twice). Off until the repository variable `TELEGRAM_ENABLED=1` |
| Access | Only Telegram **user ids** in the secret `TELEGRAM_ALLOWED_USER_IDS`. Anyone else gets one reply with their own id ("ask the owner to add you") and nothing more |
| Hosting | GitHub Actions `telegram-poll.yml` every ~10 min (free: the repo is public). Replies can take up to about 10 min. This is a known limit, fine for an MVP |
| Wording | Every message says "statistical forecast, not betting advice". No odds, no picks, no "bet" |
| Safety | The bot token stays in GitHub Secrets. Public Actions logs never print message text, user ids or tokens. Payloads are validated. Unknown commands are ignored |
| Storage | Migration `0004_telegram`: update offset, allowlist mirror, sent-messages log |
| Tests | Fake Telegram API (httpx MockTransport): allowlist refusal, offset handling (no double replies), rendering from a synthetic DB, briefing sent once, kill switch |

**Exit check (Sunday 13 Dec):**
- Dan sends `/today` from his phone and gets Soren's stored forecasts.
- A second account that is not on the list gets nothing but its own id.
- The morning briefing arrives once.
- `ruff` and `pytest` pass, and CI is green.

### Steps and who does what
1. **Dan:** reply "approve D-017" (and D-018 below if wanted).
2. **Claude:** builds it on the branch with tests, and opens a pull request. Estimated a
   few hours.
3. **Dan:** adds two GitHub secrets, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USER_IDS`.
   Claude will give exact clicks; the token never goes in chat.
4. **Dan:** merges, then sends `/start` to the bot. If he doesn't know his user id, the
   bot's reply tells him; he adds it to the secret.
5. **Dan:** sets the repository variable `TELEGRAM_ENABLED` to `1` to switch briefings on.

## Reliability fix — D-018 (proposed, small, same weekend if approved)
Aeon's maintainers say GitHub drops many scheduled runs. Soren has only two fixed runs a
day, so one dropped tick means a stale day (the health check would catch it, but only
afterwards).
- **Change:** run `sync-current` every 3 hours instead of twice. Every step is
  idempotent, and forecasts get a new revision only when their inputs change.
- **Cost:** within the free budgets: FPL 100 and football-data.co.uk 20 requests a day,
  against at most 16 and 8.
- **Telegram:** `telegram-poll` uses the same idea. Any tick processes all pending
  updates.

## After the weekend (each needs approval; order is a recommendation)
| When | Item | Decision |
|---|---|---|
| 19–21 Dec | **Phase 3 exit check:** Matchday 16 runs unattended, every match forecast before kickoff and scored after | D-014 (approved) |
| Week of 14 Dec | **Market yardstick:** closing odds stored for evaluation only (penaltyblog `implied`, Shin method); report Soren vs market | D-016 (proposed) |
| Late Dec | **Season simulation** from the *current table* (remaining fixtures only), in `/table` | new |
| Late Dec | **Challenger models** through the backtest: Elo+DC average, bivariate Poisson, pi-rating, thin-data shrinkage | new (one entry per challenger) |
| Jan | **Phase 4 research**, only with a free LLM: Scout → Skeptic → Synthesis notes; evidence stored with the time it was seen; number-grounding gate; no probabilities | D-007 |
| Jan | **Phase 6 private beta:** 2–3 testers on the allowlist, final evaluation report | D-006/D-008 |
| Optional | Polymarket read-only prices for comparison | Phase 7 |

## Explicitly not in scope
- Wagering, wallets, deposits, orders, "value bets".
- LLM-made probabilities.
- Undocumented SportyBet APIs.
- Paid APIs (D-010).
- Copying AGPL or unlicensed code (see `research/LICENSE_REVIEW.md`).


## Market and signals roadmap (D-016, D-021 approved 2026-12-13)

_Written 2026-12-13 after Bankr's review of the plan. Each step still needs its own
check; rules for paper positions are fixed in writing before they start._

Main finding to test first: simple results-only models rarely beat a sharp bookmaker's
closing price on the Premier League. Any edge is more likely where Polymarket lags the
sharp books (line-ups, late injury news, thin markets) than in the model itself.

| Week (from) | Build | Done when |
|---|---|---|
| Now | FPL "4 results missing" fixed; morning briefing on | Live matches scored |
| 14 Dec | **Market yardstick (D-016):** historical bookmaker odds (Pinnacle closing where the file has it, otherwise market average), margin removed; Soren vs market on 17 seasons (log loss, RPS, calibration, paired bootstrap) | Report says how far Soren is from the market |
| 14 Dec | FPL injury fields (status, chance of playing) stored each run | Stored with time seen |
| 19–21 Dec | Matchday 16 unattended (Phase 3 exit, D-014) | Every match forecast before kickoff and scored |
| 21 Dec | **Polymarket collector (read-only):** discover EPL markets, link to fixtures by an explicit name table, store best bid/ask and depth at T-24h, after line-ups, T-5 min, kickoff; alert on unlinked markets; record each market's resolution rule | Snapshots stored for a full matchday |
| 28 Dec | **Paper positions v1:** written rule (threshold, stake, target count), versioned; append-only ledger; scoring with closing-line value against Polymarket and the bookmaker close | Dan approves the written rule; counter starts |
| Jan wk 1 | **Bot rebuild:** understand → check → fetch → write → verify (LLM picks one request from a fixed list; code fetches; number check). Pre-match notes; Monday report | Tests pass; no free-form AI numbers |
| Jan wk 2 | Second forecast after line-ups; player-absence backtest | Backtest report |
| Jan wk 3 | News fact extractor: facts with source link and exact quote (rejected if the quote is not in the source); records whether the price had already moved | Facts stored with quotes |
| Later | Friends on the allowlist (read-only); other leagues (Champions League) only after the EPL record is proven; a paid feed only after the stage-3 bar is passed and after checking the rules where Dan lives | Separate decisions |

Never built (unchanged): automatic betting, wallet or exchange keys, deposits.
