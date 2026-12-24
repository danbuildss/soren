# Notes — build log

A running record of what we did, what we found and why, newest session first.
Every session adds an entry. Decisions themselves live in `DECISIONS.md`.

---

## 2026-12-24 — Session 1, part 36: idea — strategy templates (not a decision)

Recorded at Dan's request. **An idea only, for after the private period (end of January
2027).** Nothing is approved or built. A real proposal would be a new D-xxx entry.

- **Source:** a thread on X that Dan shared (tomu, @david_tomu, 24 Dec 2026, with a reply
  from @Ni… asking "how do you measure proven?"). The thread is third-party opinion, not
  a Soren finding.
- **The thread's claims:**
  - Retail users can't design strategies, so don't start them on an empty chat box.
  - Offer proven templates built by users and the team, and let creators take a fee.
  - "Proven" means live results over time, not backtests: win rate, drawdown, open rules,
    and the option to fork and customise.
  - It names Senpi's discovery tab as an example.
- **The screenshot Dan shared** (from Senpi, per the thread; numbers as shown on
  2026-12-24 and not verified by Soren):
  - 2,639 simulations from 2,438 setups; median ROE −0.73%; 37% positive.
  - The featured strategy showed +74.28% ROE and −28.49% drawdown after about 9 days.
  - The lesson: with thousands of runs, the top few are mostly luck. The useful part of
    that chart is that it shows the median and the losing runs, not only the winners.
- **How it could fit Soren later (paper only):**
  - A list of ready-made rules, e.g. "back Soren's favourite above 60%" or "back when
    Soren is 5+ points above Polymarket".
  - Each rule opens paper positions by itself (D-028 table), with a permanent record:
    picks, win rate, profit or loss, worst drop, and beat-the-close.
  - Users can copy a rule and change its numbers.
- **How results would be shown honestly:**
  - "Too early to tell" until about 100 to 200 picks.
  - Beating the closing price is the main early skill signal.
  - The typical result is shown next to the best ones.
  - Every rule ever tried stays visible, losers included.
- **Out of scope unless Dan deliberately changes the original brief:**
  - Real orders, wallets and automatic trading.
  - Creator fees: payments and payouts, legal advice first, and a risk of records being
    gamed for fees.
- **Evidence so far** (NOTES part 35): the markets were slightly more accurate than Soren
  on Matchday 16, so a "back Soren against the market" template has no proven edge yet.

## 2026-12-22 — Session 1, part 35: paper positions built (D-028)

- Dan approved the rule as written ("Approve paper rule").
- `/paper <team> win|draw <dollars>` opens one; `/paper` lists open ones; `/papers`
  shows every result.
- Migration 0010 `soren.paper_positions` is append-only and refuses rows opened after
  kick-off. Results are worked out when shown.
- Entry price: a fresh read of the public order book, because stored quotes exist only
  at the window times. Fallback: a stored price under 30 minutes old, else refused.
- A thin order book is flagged: "a real order this size would probably have paid more".
- Fee: shares x rate x p(1-p)^exponent, from the market's stored `feeSchedule`.
- Three-way comparison after PR 46 (run 51057049296): over 10 matches, log loss Soren
  0.910, Polymarket 0.856, bookmaker average 0.859. Over all 17 live matches, Soren
  0.905 vs bookmaker 0.935 (Hull 2-0 Spurs: Soren 51% Hull, bookmaker 21%).

## 2026-12-22 — Session 1, part 34: Matchday 16 complete; three-way report

- Chelsea 0-2 Aston Villa (21 Dec) was resolved and its verdict sent at 02:10 UTC on
  22 Dec. Pre-match note sent at 18:50 UTC.
- Matchday 16 is complete.
- football-data.co.uk updated: 160 results, all agree with FPL. The live report shows
  17 of 17 scored results confirmed by two sources (sync 2026-12-22 08:00 UTC).
- Team news running: "686 players, 0 changed" on that sync (the first store was 686
  rows at 11:00 UTC on 21 Dec).
- New `soren report live-markets`: for each resolved live call, the chance Soren,
  Polymarket (last stored price, rescaled to 100%) and Pinnacle closing gave to the
  result. Log loss is compared only over matches with all three. It runs in the
  `market-compare` workflow after the bookmaker odds load.
- First run (market-compare 51035087211, 2026-12-22 10:33 UTC): 17 resolved live calls,
  10 with a Polymarket price, 0 with a bookmaker price. The 2026-27 football-data.co.uk
  file had no Pinnacle columns: only market-average odds were stored ("40 prices stored
  {'average_closing': 20, 'average_pre': 20}"). The report now falls back to the
  average closing odds and says which it used.

## 2026-12-21 — Session 1, part 33: Matchday 16 so far; team news, rest days, record

**Matchday 16, interim (live report generated 2026-12-21 10:36 UTC):**
- 9 of 10 matches played; Chelsea v Aston Villa is on 21 Dec at 20:00.
- Average chance given to what happened over those 9: Elo 48%, Dixon-Coles 45%,
  baseline 38%.
- Best calls: Brighton 4-0 Ipswich (74%), Arsenal 3-2 Man Utd (70%). Misses: Brentford
  1-4 Newcastle (Newcastle 26%), Bournemouth 1-1 Coventry (draw 17%).
- All pre-match notes and verdicts were sent and delivered.
- The always-on bot stayed up all weekend. Issue 14 closed 19 Dec; the Sunday backup
  passed.
- The comparison with Polymarket and the bookmakers waits for football-data.co.uk's
  weekly update and tonight's match.
- My mistake: the review had been booked for "Monday 22 Dec", but the 22nd is a Tuesday.

**Dan's decisions:** D-029 approved (team news, rest days, "every call counts"). D-028
(paper positions) approved as an idea; the exact rule is written and waits for his yes.

**Built (D-029):**
- Migration 0009 `player_availability`: append-only, insert-only grants, backed up.
- `fpl.parse_availability` validates and cleans the untrusted news text.
- `repo.store_availability` stores changes only. It runs inside each FPL sync, and a
  failure there is logged without stopping the sync.
- `gather` adds `team_news` (regular players, at least 45% of the team's league minutes,
  status d/i/s) and each team's last league match within 30 days.
- Cards with detail and pre-match notes show rest days and team news. `/record` states
  that every call counts. The AI's facts include both, marked as information only.

**Found and fixed:** `test_late_confirmation_shows_in_live_report` used a real fixture
date (19 Dec 2026) that is now in the past, so the ledger refused its live forecast. It
would have turned CI red on main from 19 Dec. Fixed by moving the kickoff ahead while
the forecast is stored.

## 2026-12-19 — Session 1, part 32: Dan's league roadmap (idea) and user-needs research

**Dan's idea (not a decision):** once the Premier League works very well, add leagues one
at a time: La Liga, then Champions League, then Bundesliga, then Ligue 1. Later maybe
other Polymarket topics beyond football. Football first. Testers not before the end of
January 2027: Dan uses Soren privately until then.

**Research done** (`research/USER_NEEDS_2026-12-19.md`, for Monday's review): seven web
searches. Reddit could not be reached; the sources are mostly vendor and tipster sites,
so their numbers are marked unverified. Findings:
- The biggest complaint about tipsters is hidden losses. Soren's append-only ledger is
  its best answer to that.
- Line-ups and team news move prices most, about 1 hour before kick-off.
- Polymarket draw markets can be very thin.
- "Closing line value" is the standard way to measure yourself.
- free data for La Liga, Bundesliga and Ligue 1 looks easier to find than for the
  Champions League.
- Ideas A–G are listed there for Dan to approve or turn down.

## 2026-12-19 — Session 1, part 31: always-on bot (D-027)

**Asked:** Dan found replies too slow ("I message him, he replies me") and approved D-027
with Render (quote in DECISIONS.md).

**Done**
- `soren/telegram/server.py`: a small web server (standard library only). Telegram
  pushes each message; it checks the secret header, size and format, says "200 OK" at
  once and answers on one worker thread with the same `bot.handle` as polling. Retried
  messages are not answered twice (database). Logs counts and error types only.
- `soren telegram serve` (registers the webhook from Render's public address) and
  `soren telegram webhook info|delete`; manual workflow `telegram-webhook`.
- `telegram-poll` steps aside when the webhook is on (Telegram answers 409) and still
  sends alerts.
- `render.yaml`: free web service, secrets typed into Render (`sync: false`), webhook
  secret generated by Render, AI cap $5.
- Tests: wrong or missing secret refused, bad body refused, health page, an error does
  not stop the server, a retried message answered once, poll steps aside, blueprint
  keeps secrets out. Local smoke run of `soren telegram serve` against the test
  database: health "ok", unsigned post refused.

**Not verified yet:** a real Render deploy and a real Telegram push (needs Dan's Render
account). Render's free service sleeps after 15 idle minutes; keep-awake via
cron-job.org.

**First Render deploy failed (my mistake):** `render.yaml` installed Soren as a normal
package, so it looked for `config/` inside the Python libraries folder ("missing
.../site-packages/config/competitions.toml", reproduced locally). Fixed: editable
install, as on GitHub. Also added: the service checks the database login at start and
stops (without taking messages from the polling job) if it fails, so trying an old
password is safe.

**Second deploy (10:20 UTC):** the database check passed (Dan's soren_app password was
right). Telegram then refused the webhook: "secret token contains illegal characters".
Render's generated value has characters Telegram does not accept (only A-Z, a-z, 0-9,
_ and -). My mistake. Fixed: the header now carries a SHA-256 hash (64 hex characters)
of the secret.

**Third deploy (PR 42) is Live (as of 2026-12-19 10:30 UTC).** Verified:
- Dan sent `/today` and Soren replied "in seconds".
- telegram-poll run 50476460346 (10:30 UTC) logged `"webhook_active": 1`, still checked
  alerts, and took 36 seconds instead of 8 minutes.
- cron-job.org "soren bot awake" test run: 200 OK, body "ok", served by Render
  (`x-render-origin-server: BaseHTTP/0.6 Python/3.12.8`).
- Side effect: two "soren backup" test runs on cron-job.org started two extra backup
  runs (harmless).
- My own mistakes on the way: a non-editable install (config/ not found) and Render's
  secret characters. Also a test race found and fixed before merge.

## 2026-12-19 — Session 1, part 30: /match made easier

- Dan (morning of Matchday 16): the briefing arrived, but `/match <team>` "is not
  working". The bot's logs show no message received since 15 Dec 08:30 UTC except in a
  07:10 UTC run that crashed on a dropped Telegram connection (its summary was lost).
  Likely causes: `/match` only knew the full club name ("Man City", "Spurs" failed), and
  `/match` alone (as Telegram's command menu sends it) only replied "Which team?".
- Fixed: every provider alias in `config/teams` plus a few fan names now finds the club
  (ambiguous ones like "City" still ask); `/match` alone lists the next matches as
  tappable `/m1`, `/m2`...; a dropped connection while listening ends the run cleanly
  with `network_error` in the summary instead of crashing.
- Verified: ruff clean, tests pass.
- Dan: replies are slow. The poll run listened only 2 of every 10 minutes; now 8 (`--listen 480`, job timeout 12 minutes; runs never overlap, concurrency group `telegram`).

## 2026-12-18 — Session 1, part 29: pre-flight for Matchday 16; alert switch fixed

- Checked at 19:48 UTC, the evening before Matchday 16: all 10 matches (19–21 Dec)
  have live forecasts; `soren health` HEALTHY at 17:00 UTC; the cron-job.org
  "soren polymarket" timer runs every 15 minutes since 15:15 UTC 15 Dec and stored the
  24-hour prices for all 5 Saturday matches (5 linked, none unlinked).
- **Bug (mine, D-025):** the `telegram-poll` workflow never received the
  `TELEGRAM_ENABLED` variable, so the pre-match notes and verdicts were never sent
  (the briefing, in `sync-current`, did get it). Fixed by passing it; a test now checks.
- Issue #14 (backup on 13 Dec) is still open; the next weekly backup is Sunday 20 Dec.
- Verified: ruff clean, 195 tests pass.

## 2026-12-15 — Session 1, part 28: a lighter message layout

- Dan had no layout in mind and asked for a very good one; I designed it (wording and
  layout only, within D-025/D-026).
- Lists (briefing, `/today`) are now one line per match with the favourite in bold,
  plus "Surest" and "Most open". The full card (take, chance bars in a monospace block,
  goals, Polymarket) is on `/match` and in the pre-match note. Verdicts and `/week`
  are shorter and speak in the first person.
- Market note updated: "the markets have been more accurate than me (as of 15 Dec 2026)".
- Verified: ruff clean, 194 tests pass; preview picture made with sample numbers.
- Dan liked the layout and asked for fewer emojis: only ✅ ❌ 🔥 ⚽ are left; labels are bold words.

## 2026-12-15 — Session 1, part 27: Soren's soul, /week and the scorecard (D-026)

- Dan merged #32 and started `polymarket-history` again (run 49500274643, 08:44 UTC,
  green). All 530 single-match events linked (no unknown names left); 2,388 prices
  stored this run. Report as of 2026-12-15 09:21 UTC, 520 matches with a bookmaker
  (Pinnacle 210, market average 310): last price before the start, Polymarket log loss
  1.0242 vs bookmaker 1.0227, difference +0.0015 (−0.0029 to +0.0057), no clear
  difference; mean gap 1.6 pts at 24 h, 1.1 at the start, narrowed in 67% of matches.
- Dan: the bot could not give a roundup of last week, and the messages still feel
  bulky. Cause of the first: the AI only saw the next 20 matches and last 12 results,
  with no weekly summary, and may not do sums itself (number check).
- Read aeonfun/soul.md and aeonfun/MiroShark as untrusted data. Proposed D-026; Dan
  approved.
- Built: `soren/soul/` (SOUL, STYLE, examples) loaded into the AI instructions between
  two copies of the rules; a rule-worded one-line take on every match card (no number);
  `/week` roundup (record, best call, worst miss, Polymarket's favourites, current run),
  also in the AI's facts and reachable by typing "last week" or "roundup"; current run on
  `/record`. Polymarket prices kept for 8 days (was 3) so the roundup can use them.
- The "models agree" line now only appears when the models disagree; the take says the rest.
- Open: Dan's own layout idea for a lighter message; the cron-job.org "soren polymarket"
  timer (Dan, at home); issue #14 (backup on 13 Dec stopped on 4 late results) should
  close itself after Sunday's backup.
- Verified: ruff clean, 193 tests pass (4 new).

## 2026-12-14 — Session 1, part 26: 331 matches; more team names

- Third `polymarket-history` run (49311364372, green, finished ~14:55 UTC): 2,431 closed
  EPL events, 529 single matches, 331 linked, all their prices read (700 this run, 0
  refused). 198 matches were not linkable, all for team names not yet in the alias
  table. The run listed them; added exactly as shown: Arsenal, Brentford, Burnley FC,
  Chelsea, Crystal Palace, Everton, Leeds United, Manchester City, Manchester United,
  Nottingham Forest, Tottenham, West Ham, West Ham United FC, Wolverhampton Wanderers FC,
  Wolves.
- Result as of 2026-12-14 14:55 UTC (331 matches; bookmaker = Pinnacle closing for 60,
  market average for 262): last price before the start, Polymarket log loss 1.0578 vs
  bookmaker 1.0549, difference +0.0028 (95% interval -0.0033 to +0.0088): no clear
  difference. Mean gap 1.1 points per outcome (1.7 at 24 h); narrowed towards the
  bookmaker close in 67% of matches.
- Next: one more run to read the ~198 matches the new names unlock.

## 2026-12-14 — Session 1, part 25: first Polymarket vs bookmakers numbers

- Second `polymarket-history` run (49259988987) read closed events with the cursor
  listing (no 422) and stored prices for 273 matches (3,269 prices, 2 without a usable
  point) before the workflow's 45-minute step limit cut it off. It printed nothing,
  because the link summary came at the end. Fixed: link summary and unknown names are
  printed before prices are read, progress every 25 matches, and a clean stop after
  38 minutes (`--max-minutes`).
- First comparison (as of 2026-12-14 10:44 UTC, 272 matches, 2025-26 and 2026-27;
  bookmaker = Pinnacle closing for 60, market-average closing for 212): Polymarket's
  last price before kickoff log loss 1.0516 vs bookmaker close 1.0486, difference
  +0.0030 (95% interval -0.0037 to +0.0100): no clear difference. Mean gap 1.2 points
  per outcome; at 24 h 1.7 points. The gap narrowed towards the bookmaker close in 66%
  of matches. Polymarket's three prices summed to 1.001 on average.
- Not yet complete: early 2025-26 matches are missing (likely short team names not yet
  in the alias table); the next run prints them.

## 2026-12-14 — Session 1, part 24: first past-prices run refused (HTTP 422)

- db-migrate applied 0007 and 0008 at 09:25 UTC (before the next bot run).
- First `polymarket-history` run (49255636782) failed after 17 seconds: Gamma `/events`
  answered HTTP 422 while paging closed EPL events by `offset`. Nothing was stored.
- Fix: read closed events with Gamma's cursor listing (`/events/keyset`, `after_cursor` /
  `next_cursor`, no `offset`). Source for that endpoint: the open-source
  `polymarket-pandas` 0.13.3 client on PyPI (docs.polymarket.com is not reachable from
  this session), so it is treated as unverified; if it is refused, the job falls back to
  `/events` with `offset` and keeps the pages read before a refusal.

## 2026-12-14 — Session 1, part 23: Soren's identity and new messages (D-025)

- Dan sent screenshots of the morning message and said it looked unorganized; he asked
  for a clear, detailed, agent-like Soren with an identity. Proposed D-025 with a mock-up;
  Dan approved it ("approve D-025").
- Built: `soren/telegram/look.py` (identity, layouts). The briefing, /today and /match
  now show one headline view (Dixon-Coles, the most accurate model in the backtest),
  expected goals, how far the models agree, the other models on one line, and the latest
  Polymarket price when collected. Results are marked ✅/❌; /record shows the running
  record. New: a pre-match note about 1 hour before kick-off and a verdict after each
  result, once per match (migration 0008). Messages are Telegram HTML; long ones are
  split at blank lines. The AI prompt now speaks as Soren; numbers still come only from
  data.
- Next: Dan merges, runs db-migrate (0008, and 0007 if not yet done).

## 2026-12-14 — Session 1, part 22: the data timer works; a budget clash fixed

- cron-job.org's "soren data" timer fired on its own at 23:00 UTC 13 Dec, then 02:00,
  05:00 and 08:00 UTC 14 Dec (all green after the first). The 23:00 run (49175909548)
  failed one step: the results check was refused because the day's odds loads had used
  the same football-data.co.uk budget (40). My design fault. Odds loading now has its own
  budget (`football_data_uk_odds`, 60 a day). Alert issue 27 closed itself at 02:00.
- PR 26 (D-024) merged 09:08 UTC. Still waiting: db-migrate (0007), the first
  `polymarket-history` run, and the "soren polymarket" timer, which has not fired on its
  own since the test at 21:43 UTC 13 Dec (no `polymarket-collect` runs as of 09:10 UTC).

## 2026-12-13 — Session 1, part 21: past Polymarket prices (D-024)

- Probe 4 (run 49168278924, 21:47 UTC) was green: the Data API v2 returns past prices
  for closed EPL match markets back to 15 Aug 2025 (Liverpool v Bournemouth). Points are
  1 minute apart for the last week, 5 minutes for older weeks, 3 hours for last season.
  `as_of` returns the last point before that time; a range can end on the settled 1 or 0.
  Old titles have no "FC". Dan approved D-024 ("approve D-024").
- Built: migration 0007 (`polymarket_history`, append-only; a stored price must be from
  before the listed start), `soren polymarket backfill` (all closed EPL events, oldest
  first; prices 24 h, 3 h, 1 h and 60 s before the start; resumable; own budget of 8,000
  requests a day), `soren report polymarket` and the manual `polymarket-history`
  workflow.
- Safety rules in the code: a match is used only if Soren's fixture finished, kickoff
  times agree within 15 minutes and Polymarket's settlement agrees with Soren's result.
  A price is used only if its whole time bucket ended before the start, so a 3-hour point
  that covers kickoff is stored as "no price" with the reason, never used.
- Names: the six short names seen in probe 4 were added (Liverpool, Bournemouth, Aston
  Villa, Newcastle, Brighton, Fulham). The first run lists every other name it cannot
  map; those are added after the run, from what it printed, never guessed.
- Next: Dan merges, runs db-migrate (0007), runs `polymarket-history`. Then I add the
  names it lists and he runs it once more.

## 2026-12-13 — Session 1, part 20: Polymarket collector (D-023)

- Probe 3 (run 49166408527, ~21:33 UTC) was green: 11 open match events (Hull v Spurs
  14 Dec, Matchday 16, Chelsea v Aston Villa 21 Dec), each with home / draw / away
  `moneyline` markets. Example (as of 21:33 UTC): Hull v Spurs Yes prices 0.205 / 0.265 /
  0.535, spreads about 1 cent. Past prices: `/prices-history` answered HTTP 410 three
  ways, even for a match closed that evening, so Soren must save prices itself.
- Built the collector: migration 0006 (`polymarket_markets`, `polymarket_quotes`,
  append-only), `soren polymarket collect`, workflow `polymarket-collect` (cron-job.org,
  every 15 minutes). Windows: about 24 h, 3 h, 1 h and the last 20 minutes before kickoff.
  No match within 25 hours: no request. Polymarket team names added as exact aliases.
- Dan shared a research report from his Grok bot (saved as
  `research/POLYMARKET_LEADS_2026-12-13.md`, unverified leads). Its claims that matter:
  CLOB price history was retired on 2026-12-11 in favour of the Data API v2
  (`data-api.polymarket.com/v2/prices-history`, `as_of` / `start`+`end`), which would let
  Soren read past matches' prices; football-data.co.uk's 2026-27 file has no Pinnacle
  columns (our own load agrees: 2026-27 has market average only; 2025-26 has Pinnacle
  for 210 matches); V2 markets may name tokens `positionIds`; a Polymarket engine change
  is rumoured for 14 Dec. Probe 4 tests the Data API v2 on the newest, oldest and a middle
  closed EPL match; the collector also reads `positionIds`.
- db-migrate applied 0006 (21:38 UTC). Dan added the cron-job.org "soren polymarket"
  timer (every 15 minutes; test run 204 at 21:43 UTC). The first run (49167846740)
  failed at once: the workflow passed trigger "dispatch", which `agent_runs` does not
  allow. Fixed to "schedule"; the CLI now limits the choices and a test checks the
  workflow against the migration.
- Next: Dan runs db-migrate, adds the 15-minute timer; then the first comparison with
  Pinnacle once Matchday 16's closing prices are published.

## 2026-12-13 — Session 1, part 19: D-023 approved; Polymarket discovery probe

- Dan approved D-023 (read-only Polymarket collector compared with Pinnacle).
- This session cannot reach Polymarket (network allowlist), so step 1 is a discovery
  probe run on GitHub: `soren polymarket probe` (workflow `polymarket-probe`) lists the
  Premier League sports entry, open events, each market's question, outcomes, prices,
  best bid/ask, fees and resolution text, and one order book. It stores nothing and
  needs no database. The collector's parser and name table are written from its log.
- Endpoint shapes are from Polymarket's public agent-skills notes (re-read 2026-12-13);
  the probe tolerates both list and paged responses.
- First probe (run 49165432812, 13 Dec): Polymarket reachable; 111 open items tagged
  `epl` (season winner, top scorer, player props, corners, Man City cases); a live order
  book read fine (Arsenal title "Yes": best bid 0.74, best ask 0.75). The match result
  markets were not in the 40 listed, and matching "premier league" in sport names wrongly
  picked cricket's Indian Premier League. Probe 2 matches the sport code `epl` exactly,
  lists only single-match events, and tests reading past prices (`/prices-history`).
- Probe 2 (run 49165995907, 21:3x UTC): the EPL sport code is `epl`, series 10188,
  resolution source premierleague.com. 78 open events; each match has a result event
  (slug like `epl-liv-tot-2026-12-19`, 3 markets) plus "- More Markets" and "- First
  Team to Score" side events. Markets carry `sportsMarketType`, `gameStartTime`, and
  fees `sports_fees_v3` (rate 0.05, taker only). Events carry Optic Odds fixture ids.
  Rules say "first 90 minutes of regular play plus stoppage time". 230 closed match
  events seen. `/prices-history` for a closed market answered HTTP 410 and stopped the
  run. Probe 3 skips side events (" - " in the title) and logs refused history calls.
- The cron-job.org "soren data" job had never run on its own (its history was empty);
  Dan's schedule now shows every 3 hours from 00:00 Lagos time.

## 2026-12-13 — Session 1, part 18: first market comparison (D-016)

- D-022 merged; sync run 49147817985 (18:36 UTC) was fully healthy: 4 provisional
  results used, first live forecast scored (Manchester City 3-3 Chelsea), 33 forecasts
  written with no abstentions.
- `market-compare` run 49156182847 finished in about one minute: 17 seasons, 6,220
  matches, every name mapped, 0 score mismatches, 0 missing fixtures.
- Result (as of 2026-12-13 19:55 UTC, backtest forecasts): the market beats every Soren
  model on every yardstick, and the 95% intervals exclude zero. Against Pinnacle closing
  (4,276 matches, 2014-15 to 2025-26) log loss is market 0.9524, Dixon-Coles 0.9713,
  Elo 0.9727, baseline 1.0654. Dixon-Coles trails in 11 of 12 seasons (2019-20 level).
- The fixed value rule (EV > 5% at Pinnacle's pre-round price) has mean CLV of -3.5%
  (Dixon-Coles, t = -21.2) and -4.1% (Elo): the price moved away from the model. Flat
  returns -1.8% to -3.5%, intervals include zero. No edge; D-021 stage 2 bar not met.
- Meaning: Soren's own numbers are not a source of bets. Per Bankr's review, the likelier
  edge is Polymarket prices lagging sharp bookmakers, which needs Polymarket prices.

## 2026-12-13 — Session 1, part 17: why results were missing; D-022 approved

- Sync run 49144822706 (18:08 UTC) named the cause: FPL showed 7 played matches as
  `finished_provisional` with 90 minutes and a score, but never `finished` (the four from
  12 Dec were over 24 hours old). Soren accepts only final results, so it waited.
  The cross-check with OpenFootball agreed on all 50 comparable results.
- Dan approved D-022: after 6 hours the provisional full-time score is used, flagged
  `provisional_result_used`, and corrected through the existing score_changed /
  superseding-resolution path if FPL changes it.
- The second `market-compare` run (49144298654, old slow code) was also cancelled at
  20 minutes after reaching 2017-18, and it reloaded 2010-11 onwards: the first run had
  saved nothing. The odds command used one transaction for the whole run, so a cut-off
  run lost everything. It now commits each season as it finishes.
- Dan merged the faster odds loading (PR 17) and started sync runs by hand; the
  cron-job.org data timer still needs checking.

## 2026-12-13 — Session 1, part 16: faster odds loading; first comparison run timed out

- `db-migrate` applied 0005. The first `market-compare` run (49138600283) was cancelled
  at its 20-minute limit after loading 2010-11 to 2016-17 (7 seasons, 2,660 matches):
  every team name mapped, 0 score mismatches, 0 missing fixtures. Pinnacle prices start
  in 2012-13; 2010-11 and 2011-12 have the market average only.
- Cause: one database round trip per match and per price. Now one fixture query and one
  batched insert per season. The load step has its own 20-minute limit, so the report
  still runs on whatever was loaded, and a rerun carries on from stored seasons.
- The weekly backup fired from GitHub's own schedule at 18:00 UTC (15 hours late). The
  export and verify passed (18 tables); only its health check failed, on the same 4
  missing results from 12 Dec. No data sync has run since 14:32 UTC, so the cron-job.org
  "soren data" timer is still not firing (as of 18:03 UTC).

## 2026-12-13 — Session 1, part 15: D-016 and D-021 approved; bookmaker comparison built

- Dan approved D-016 and D-021 after reading Bankr's review, and turned on the morning
  briefing (`TELEGRAM_ENABLED`). The roadmap is in `BUILD_PLAN.md` ("Market and signals
  roadmap").
- **Built:** odds import from football-data.co.uk (`soren ingest odds`; migration
  `0005_market_odds`, append-only), and the comparison report (`soren report market`)
  with a fixed-rule value check (CLV, flat-stake return). The `market-compare` workflow
  runs both. 162 tests pass.
- **Team names:** football-data.co.uk names for clubs not in 2026-27 were added from its
  usual spelling. They are exact matches only, and the first run reports any name that
  doesn't match.
- **Budget:** football-data.co.uk raised from 20 to 40 requests a day. That covers 8
  confirmation runs a day plus the one-off 17-season load.
- Not yet known: which odds columns each season's file has. The run log will show it.

---

## 2026-12-13 — Session 1, part 14: AI chat live; cron-job.org as the clock; 4 results waiting

- **Bot:** Dan added `BANKR_LLM_KEY`. Poll run of 08:57 UTC: 2 messages, 1 command, 1 AI
  answer that passed the number check. The bot is @asksorenbot.
- **Scheduler:** no `schedule` run had ever started until about 09:00 UTC on 13 Dec
  (one `telegram-poll`, one `sync-current`), then none again by 14:27. Dan chose
  cron-job.org (D-020). Three jobs call `workflow_dispatch`, and all three test runs
  returned 204. The token expires 2027-03-13.
- **Data:** the sync runs at 08:09, 09:07 and 14:33 UTC all reported "4 played match(es)
  still have no result". FPL has not marked them `finished`, so nothing is scored yet,
  and new forecasts abstain (9 abstentions at 14:33; existing forecasts are kept). The
  log did not name the matches. Now the FPL step logs, for each, what FPL reports
  (started, finished_provisional, minutes, score), and the health check names them.
  The fix waits on that evidence.

---

## 2026-12-12 — Session 1, part 13: bot setup, and a reply that did not arrive

- Dan ran `db-migrate` (0004 applied, run 49026755336) and added the bot secrets.
- Poll run 49031031794 received Dan's `/today` and handled it as a command, but no reply
  reached Telegram. The log showed counts only, so Telegram's reason was invisible.
- Fix: a refused reply now fails the run (red) and the log shows Telegram's reason (never
  the token or message text) and the bot's public @name.

---

## 2026-12-12 — Session 1, part 12: the Telegram bot (D-017, D-018, D-019)

**Asked:** Dan approved D-017 and D-018, and Bankr's AI for typed questions at $5 a day
(written up as D-019).

**Done**
- `soren/telegram/`: Bot API client, commands, typed questions, daily briefing.
- Migration `0004`: bot state, updates (no message text), sent log (one briefing per
  day, enforced by a unique index), `ai_usage`.
- AI chat (D-019): one Bankr call per question, no tools. Every number in the answer must
  be in the facts or the question, or the plain data reply is sent instead. The
  estimated cost is logged; no call can take the day past $5, or past 200 calls.
- `telegram-poll` workflow (every 10 min, listens 2 min); briefing step and 3-hourly
  schedule in `sync-current`; health check for the bot once it has run.
- 14 new bot tests plus a backup guard test; 154 tests pass; ruff clean.

**Found and decided**
- Backups are GitHub artifacts and the repository is public, so anyone signed in to
  GitHub can download them. Chat tables are therefore **not** backed up, and message
  text is never stored. A test now requires every table to be backed up or deliberately
  excluded.
- The Bankr endpoint and model names come from Aeon's code (`https://llm.bankr.bot`,
  Anthropic-style API). They are not yet tested live: the first real question will tell.
  If it fails, the bot falls back to plain data and logs the error kind.
- The cost estimate uses high prices on purpose ($5/$25 per million tokens), so the real
  spend should be below the logged figure. Check against Bankr's credit page.

**Next:** Dan merges, runs `db-migrate`, adds the secrets; then check the first replies.

---

## 2026-12-12 — Session 1, part 11: competitive and engineering research

**Asked** (Dan's research brief): study the Tier 1–4 references in their code, not only
their READMEs, and write `research/*.md`, `ARCHITECTURE.md` and `BUILD_PLAN.md`. Aim for
a private MVP this weekend; markets stay read-only.

**Done**
- Cloned and read 15 repositories at their latest commits.
  - `codebyollie/forecast-agents` is not reachable.
  - GitHub issues and releases can't be read from here (the API is scoped to Soren), so
    soccerdata issue #977 is unread.
- This environment's network blocks the company websites, so for those we had web
  search only, labelled as claims. ForecastFC, KickoffHour and SharpPunter: nothing found.
- Wrote:
  - `research/COMPETITORS.md`, `OPEN_SOURCE.md`, `DATA_PROVIDERS.md`,
    `FORECASTING_MODELS.md`, `AGENT_ARCHITECTURE.md`, `LICENSE_REVIEW.md`;
  - `BUILD_PLAN.md`;
  - an updated `ARCHITECTURE.md` (current state plus the proposed MVP parts).

**Findings verified in code**
- The Open Model:
  - its season odds ignore points already won (`simulateSeason` takes only the club
    list);
  - its constants are fixed, carried over from internationals;
  - it has no automated tests;
  - its proof of timing is git commit time;
  - its club Brier is 0.6006, against 0.5743 for the market.
- The World Cup model's "walk-forward" backtest starts from hand-set priors for the 48
  finalists, which is a possible look-ahead.
- Penaltyblog's docs point to an agent `SKILL.md` that is not in `master`.
- Aeon:
  - debt-ledger cron catch-up (GitHub drops scheduled ticks);
  - Telegram polling with chat **and** user allowlists;
  - memory as git-committed Markdown;
  - a paid LLM on every run;
  - the example instance's last heartbeat was 2026-11-12.
- Orric: "not assessed is never safe", and the LLM never overrides the engine. This is
  Soren's own pattern.
- SumukhaK: an automatic check that every number in an LLM answer comes from the API.
- Soren already has the "future results can't change earlier forecasts" leakage test.
- StatsBomb terms forbid redistribution and commercial use of the data or analysis
  derived from it.
- MiroShark is AGPL; yukunai has no licence. Ideas only from both.
- Soren's repository is public and has no licence file.

**Proposed:**
- D-017: private read-only Telegram MVP, no LLM.
- D-018: `sync-current` every 3 hours.
- D-016 still waiting.

---

## 2026-12-12 — Session 1, part 10: studied the reference projects

**Asked** (Dan): study the forecasting projects from the brief, including their engines
and GitHub repositories.

**Done**
- Read The Open Model, football-predictor, MiroShark, StatsBomb open data and Polymarket
  agent-skills from GitHub.
- Used web search for Quotient, ClubElo and Opta. This environment's network blocks
  those sites.
- footlab.ai, forecastfc.com, kickoffhour.com and sharppunter.com could not be read, and
  searches found nothing about them.
- Write-up: `docs/REFERENCES.md`.

**Main findings**
- The Open Model is closest to Soren: Elo → Dixon–Coles with fixed constants, and
  pre-kickoff snapshots committed to git.
- Its own figures: club Brier 0.6006, against 0.5743 for the betting market. It rejected
  an xG change that improved accuracy but hurt calibration.
- MiroShark and Quotient let an LLM make the numbers, which breaks our rules. Do not use
  them.

**Proposed:** D-016, betting odds as an evaluation yardstick only. Not built; waiting for
Dan.

---

## 2026-12-12 — Session 1, part 9: first backup run failed (my bug), fixed

**What happened:** Dan merged the second source and ran `backup` (run 48994717976).
- Export worked: 15 tables, e.g. 6,460 fixtures, 14,133 forecasts, 20 snapshots.
- Verify failed: `field larger than field limit (131072)`. Stored snapshots hold whole
  API responses, far bigger than Python's default CSV field limit. My tests only used
  small payloads, so they missed it. Dan did nothing wrong.
- The alert system worked as designed: it opened issue #8 (email to Dan).

**Fix:** `verify_backup` lifts the CSV field limit while counting rows, then puts it
back. A new test stores a payload over 131,072 characters and does export → verify →
restore. It fails on the old code and passes on the new one. 139 tests pass.

**Result:** Dan merged pull request 9 and re-ran `backup` (run 48995561812, green):
- Export, verify and upload all passed. The artifact `soren-backup-2` is 0.9 MB and is
  kept until 2027-03-12.
- Health: all 7 checks passed. For example, 6 matches in the next 48 hours are all
  forecast.
- Issue #8 closed itself at 16:07 UTC.

---

## 2026-12-12 — Session 1, part 8: second results source (D-009)

**Done** (Dan: "approve football-data.co.uk")
- `providers-check` run 48993151589 probed football-data.co.uk:
  - 140 results for 2026-27, the same count as FPL;
  - latest result 6 Dec;
  - 20 teams;
  - HTTPS works, no key needed.
- Added `football_data_uk` aliases for the 20 clubs, using the names observed in that run
  (none were guessed).
- `soren ingest confirm` downloads the season CSV and stores it as a snapshot, keeping
  only the result columns (no odds). Each row becomes a fixture observation. It never
  changes a fixture row, and a result for an unknown fixture is flagged, not created.
- Runs in `sync-current` between the FPL download and scoring.
- New health check, "sources agree": fails if any two sources give different final scores
  this season. The primary (FPL) score is never overwritten.
- The live report now counts "confirmed by two independent sources" from the latest
  observations. A confirmation that arrives days after the match is therefore counted,
  while resolutions stay unchanged.

**Verified:** 138 tests pass, 5 of them new. They cover: observations only, with fixtures
untouched; no odds stored; idempotent; a disagreement fails health and doesn't change the
score; unknown fixture flagged; unknown team refused; a late confirmation shows in the
report; half-time sanity checks.

**Next:** Dan merges and runs `backup` once. Optional later: map the names used in older
football-data.co.uk seasons, to confirm all 17 historical seasons from two sources.

## 2026-12-12 — Session 1, part 7: backend hardening (D-015)

**Asked:** Dan wants a full rundown of where Soren is, confirmation that the jobs run
without him clicking (they do: cron schedules on `main`; the first unattended run is
22:47 UTC tonight), and a solid backend before any front end or Telegram. He approved
backend hardening.

**Done**
- `soren health`: turns the run red if any of these is true:
  - the download is stale or a played match has no result;
  - a daily job has not succeeded in 36 h, or its last run failed;
  - a match in the next 48 h is missing a forecast;
  - a finished match has gone more than 12 h without being scored.

  Abstentions are reported but don't fail the check. It runs at the end of
  `sync-current` and in the weekly `backup`.
- Failure alerts: a failed run opens one GitHub issue per workflow, mentioning the owner
  so GitHub sends an email. Repeat failures add comments; the next success closes the
  issue. Composite action `.github/actions/alert`. All four paths were tested with a stub
  `gh`.
- Weekly backup: `soren backup export / verify / restore`.
  - Every table is saved as gzipped CSV, with a manifest of row counts and SHA-256
    checksums.
  - The weekly `backup` workflow keeps each copy for 90 days.
  - Restore goes into an empty database only, with ledger triggers bypassed for that
    session. It was tested end to end: ids are kept, sequences continue, and triggers are
    active again afterwards.
- Supabase pausing: the docs say free projects pause after about a week of low database
  activity, and a Supabase staff answer says small writes count. Soren writes twice a
  day, so no extra job is needed. See `docs/OPERATIONS.md`.
- D-009: options were researched and written up in `docs/PROVIDERS.md`. The
  recommendation is football-data.co.uk (free CSV, no key), subject to a read-only probe
  now in `providers-check`. Team-name aliases are added only once the real names are
  seen.
- `docs/OPERATIONS.md` runbook written; PLAN phase marks updated.

**Caught along the way**
- Two existing CLI tests started reaching the real internet through the new probe. They
  now mock it, and no test touches the network.
- The first backup draft had leftover row-counting code. It was cleaned up before
  testing.

**Verified:** 133 tests pass, 11 of them new. On the local copy, `backup export` and
`verify` worked, and `health` correctly reported unhealthy, because the local copy has
no FPL data.

**Next:** Dan merges, then runs `providers-check` (D-009 probe) and `backup` once. My own
check at 07:45 UTC tomorrow will confirm that the scheduled runs fired.

## 2026-12-12 — Session 1, part 6: first real live forecasts

**Done**
- PR #4 (Phase 3) merged. Dan ran `sync-current` by hand; run 48991025298 succeeded.
- FPL sync: 380 fixtures (3 updated). Cross-check: 50 of 50 agree.
- **First live forecasts: 33 stored (11 matches × 3 models), 0 abstentions.** They cover
  Man City v Chelsea (12 Dec 17:30 UK) through the 19 Dec 15:00 matches.
- Nothing has been resolved yet. The first live forecast to be scored is Man City v
  Chelsea, by the 22:47 UTC run tonight or the 07:17 run tomorrow, depending on when FPL
  marks the match finished.

**Checked**
- Elo gives Man City v Chelsea and Man City v Hull City the same rounded chances
  (62/22/16). It is not a bug: Elo currently rates Chelsea and Hull about the same. On
  the local copy they are 1523 v 1505, which gives 67% v 69% for a City win. Dixon-Coles
  separates the two matches (61% v 50%), because it also uses goals.
- This afternoon's 15:00 matches had already kicked off before the first run, so they
  have no live forecast and will not be scored.

## 2026-12-12 — Session 1, part 5: Phase 3 — live forecasts and scoring

**Done** (D-014 approved by Dan: "approve Phase 3")
- `soren forecast live`: every model forecasts every match in the next 7 days, and each
  forecast is stored in the ledger before kickoff. A new revision is written only when
  the inputs change. Every forecast stores a fingerprint of the training results it used.
- Stale-data rule: if the FPL download is over 36 hours old, or a played match has had no
  result for over 6 hours, Soren writes no new forecasts. A fixture with no forecast yet
  gets a stored abstention; an existing forecast is left standing.
- `soren resolve`: records final scores with their sources and scores the last revision
  of each model. A corrected score supersedes the old resolution and is scored again;
  nothing is edited.
- Postponements: FPL removes the kickoff time, and Soren now marks the fixture
  `postponed`. Before this, a postponed match would have stayed "scheduled" in the past,
  which would have blocked all forecasts.
- `soren report live` writes `reports/live_en.1.md`: upcoming chances, the scorecard and
  recent results.
- All of this runs in the twice-daily `sync-current` workflow after the download.

**Bug caught before shipping**
- Production jobs run in one database transaction. The forecast cutoff came from the
  wall clock and was a millisecond after the ledger's own timestamp, so the database
  rejected every forecast. Found by running the real command locally; the tests had used
  autocommit and missed it. Fixed by using the transaction time. A new test runs in one
  transaction; it fails on the old code and passes on the new.

**Verified**
- 123 tests pass, 9 of them new. They cover the 7-day window, the 5-minute lead, revision
  only on new inputs, stale-data abstention, the missing-result rule, resolution and
  correction, no scoring of postponed matches, the report, and postponed fixtures
  returning to scheduled.
- Local copy (no FPL data): the job correctly abstained on all 30 forecasts, and a rerun
  wrote nothing new.

**Next:** Dan merges, then runs `sync-current` once to store the first real live
forecasts. Exit check: Matchday 16 from 19 Dec.

## 2026-12-12 — Session 1, part 4: first real backtest

**Done**
- PR #2 (Phase 2) merged. CI was green before the merge.
- Dan ran the `backtest` workflow, run 48989114803, which succeeded. It used 6,220
  finished matches from Supabase (2010-11 → 2026-27), including FPL results for this
  season.
- The report was copied from the run log into `reports/evaluation_en.1.md`.

**Results (as of 2026-12-12 15:05 UTC)**
- Held out: 4,700 matches in 429 weekly blocks. 4,575 were forecast by all three
  models. Dixon-Coles abstained on 125, because promoted clubs lacked recent matches.
- RPS (lower is better): baseline 0.2324 · Elo 0.2012 · Dixon-Coles 0.2004 ·
  uniform 0.2383. Elo and Dixon-Coles are clearly better than the baseline, with 95%
  intervals entirely below 0. Their difference from each other is small.
- Goal markets: no meaningful edge over the baseline for over 2.5 goals or both teams to
  score.
- Ledger: 14,100 backtest forecasts stored (4,700 per model). The database accepted
  every one, so every training cutoff was before kickoff.

**Note:** the Elo id is `elo@0.1.0+494e8116`, not `+b3d559e6` as in the local run. The
`min_mapping_matches` setting was added to its parameters after the local run, which
changed the hash. Its value (200) is the same as before.

## 2026-12-12 — Session 1, part 3: Phase 2 — models and backtest

**Done**
- PR #1 merged into `main`. Phase 2 built on a fresh branch from `main`.
- Three models (`soren/models/`): league-frequency baseline, Soren's own Elo with an
  ordered-logit draw model, and Dixon-Coles (penaltyblog) with time-decay weights.
  They abstain instead of guessing; for example, Dixon-Coles abstains for a promoted club
  with fewer than 6 recent matches.
- Walk-forward backtest (`soren/evaluation/`): weekly blocks. Each block is refitted only
  on results known before it started.
- Scores: RPS, Brier, log loss, calibration table and ECE, over 2.5 and BTTS Brier, and a
  paired bootstrap against the baseline.
- `soren backtest run` command and a manual `backtest` workflow. With the store option,
  backtest forecasts go into the append-only ledger, and a rerun adds nothing.
- `docs/EVALUATION.md` written. 114 tests in total, 21 of them new. The new tests cover
  leakage (changing future results leaves earlier forecasts unchanged), determinism,
  valid probabilities and abstention.

**Verified (as of 2026-12-12, local copy of the data: OpenFootball only, no FPL)**
- Held-out 2014-15 → 2026-27: 4,610 matches; 4,487 forecast by all three models.
- RPS on the common set: baseline 0.2326 · Elo 0.2010 · Dixon-Coles 0.2003 ·
  uniform 0.2384. Elo and Dixon-Coles are both clearly better than the baseline, with
  bootstrap intervals entirely below 0. Elo and Dixon-Coles are close to each other.
- Goal markets: Dixon-Coles is barely better than the baseline on over 2.5 and not
  better on both teams to score. We should not claim an edge there.
- Run time: about 42 seconds.
- The official numbers will come from the `backtest` workflow on Supabase. That data
  includes this season's FPL results.

**Changed along the way**
- CI now installs the `models` extra (penaltyblog).

## 2026-12-12 — Session 1, part 2: connecting Supabase

**Done**
- Dan created the Supabase project `soren` (region eu-west-1) and the `soren_app` login.
- GitHub Secrets added: `DATABASE_ADMIN_URL` (admin, migrations only) and `DATABASE_URL`
  (`soren_app`, everyday jobs).
- `db-migrate` workflow: all three migrations applied in Supabase; `soren_app` grants applied.
- `ingest-history` workflow: 17 seasons / 6,460 fixtures / 6,130 with results loaded into
  Supabase in ~40 seconds — same numbers as the local test run.

**Problems and fixes**
- CI failed on GitHub: `uv venv` clashed with the environment setup-uv already creates →
  `--allow-existing`. Then a too-long line from an unchecked edit → fixed; rule re-learned:
  run `ruff` after every edit, not just before the first commit.
- First `db-migrate` failed with "password authentication failed": the main database
  password in `DATABASE_ADMIN_URL` did not match → Dan reset it to letters+numbers only and
  updated the secret → green. (Supabase's placeholder is `[YOUR-DATABASE-PASSWORD]`.)
- First `ingest-history` ran 19 minutes and was cancelled: writes went row by row
  (~20,000 network round trips from GitHub to Supabase in Ireland). Local testing hid this
  because the database was on the same machine. → Batched writes per season (now ~40 s for
  everything). Seasons it had already saved were kept, and the re-run left them unchanged.
- Cancelled runs leave a "running" job record; stale timeout lowered from 2 h to 25 min
  (must stay longer than the 20-minute workflow timeout).
- Workflow logs showed no progress (Python output buffering) → `PYTHONUNBUFFERED=1`.

**Lesson:** test performance against a remote database, not only a local one.

- API-Football key saved as `API_FOOTBALL_KEY`.
- Football-Data.org: Dan's browser showed a safety warning on the sign-up site → stopped,
  nothing entered. It is an optional source, so it is paused; `providers-check` now reports
  a missing optional source as "skipped" instead of failing.

- `providers-check` (verified live from GitHub Actions): OpenFootball OK; API-Football key
  OK — Free plan, active, 100 requests/day. Current season 2026 (2026-08-21 .. 2027-05-30),
  coverage flags all true. **But** `/fixtures` for 2026 was refused: "Free plans do not
  have access to this season, try from 2022 to 2024." → D-004 updated with the evidence.
- Bug of mine: that refusal still showed green. Fixed: a refused season now fails the check.

- Dan decided: **no paid services during testing** (D-010) → no API-Football upgrade.
- Proposed instead: the official Fantasy Premier League public feed for current-season
  fixtures/results (free, no key, no sign-up) — D-011. Added to `providers-check` so it
  is verified from GitHub (the build sandbox cannot reach it).

- `providers-check` verified the FPL feed live: 20 teams, 380 fixtures, 140 finished with
  scores (gameweeks 1–14), next kickoff 2026-12-12 15:00 UTC.
- Dan approved D-011 → built `soren ingest current` + `sync-current` workflow (twice a day).
  It refines OpenFootball's 2026-27 rows (UTC kickoffs, the 90 missing results) and compares
  every result both sources have. `ingest history` now defaults to the last completed season.
- FPL team names mapped by name (ids change each season); only the teams part of the
  1.5 MB bootstrap payload is stored.
- 91 tests passing.

- First `sync-current` run (GitHub → Supabase): 380 fixtures, 140 finished, 0 missing
  results. **Two-source check: 50 results compared (matchdays 1–5), 50 agree, 0 disagree.**
- Bug of mine found in that log: FPL has no half-time scores, and its updates blanked 45
  half-time scores from OpenFootball (5,717 → 5,672). Fixed: a provider that doesn't publish
  a value can't erase it; each sync also restores erased half-times from stored observations.
- Coverage report now names the source of each warning and counts results confirmed by two
  sources (it previously showed OpenFootball's stale "90 missing" warning without context).

- Re-run of `sync-current`: 45 half-time scores restored (5,717 again), 50 results
  confirmed by two sources, 0 disagreements.
- Dan approved Phase 2 (D-012) and asked for a PR; the repo had no `main` → created `main`
  from an empty initial commit and opened the first PR (D-013).

**Next:** Dan reviews/merges the PR; Phase 2 (models + backtest).

---

## 2026-12-12 — Session 1: foundation & historical data

**Asked:** Dan sent the founding brief (`docs/BRIEF.md`) and asked to start with the
architecture, provider access and the historical data pipeline.

**Built**
- Project skeleton (Python 3.12), config files, CLI.
- Database migrations, tested on a real PostgreSQL 16:
  - `0001` foundation: competitions, seasons, teams, provider mappings, raw snapshots,
    fixtures, observations, data-quality issues, job runs, API request log.
  - `0002` forecast ledger: forecasts can never be edited or deleted; live forecasts are
    stamped by the database clock and refused after kickoff; backtests must use a training
    cutoff before kickoff; probabilities must add up to 1.
  - `0003` least-privilege grants for the `soren_app` login.
- OpenFootball import: download → check → store; safe to re-run.
- Access checks for API-Football and Football-Data.org.
- GitHub workflows: `ci`, `db-migrate`, `providers-check`, `ingest-history`.
- 71 automated tests.

**Verified**
- Live import: 17 seasons (2010-11 → 2026-27), 6,460 fixtures, 6,130 with results.
  Second run changed nothing.
- Result rates look realistic (e.g. home wins dropped to 37.9% in 2020-21, the
  empty-stadium season; 2023-24 averaged 3.28 goals).
- Licences: OpenFootball CC0 (public domain); penaltyblog MIT, installs on Python 3.12.

**Found in the data** (details: `docs/data-audit.md`)
- 66 matches in 2019-20 dated a year early → fixed by a narrow rule, each fix logged.
- This season's file has results only up to 20 Sep (Matchday 5); 90 results missing →
  marked "result unavailable"; live results must come from API-Football.
- 56 spellings for 42 clubs → explicit name list; unknown names stop the import.
- 0-0 results are written three different ways → all handled.

**Bugs caught by tests before shipping**
- Ledger used reserved Postgres error codes → removed.
- A forecast revision could skip linking to the previous one → now enforced.
- The ingest workflow would have run migrations with the restricted login → split into a
  separate admin-only `db-migrate` workflow.
- Coverage report called single-source scores "verified" → reworded.

**Could not do**
- Reach API-Football / Football-Data.org: no keys yet, and the build sandbox blocks those
  sites. To be checked with the `providers-check` workflow on GitHub.
- Use Supabase: project not created yet (Dan is creating it).

**Follow-up in the same session:** Dan asked for a full phased plan, all planned
documents and this notes file → added `PLAN.md`, `TASKS.md`, `NOTES.md` and starter
files for `docs/PROVIDERS.md`, `SECURITY.md`, `EVALUATION.md`, `RESEARCH.md`,
`TELEGRAM.md`, `OPERATIONS.md`.

**Commits:** `c4383b0` Phase 1 · `dcb652a` report wording · (this update).

**Next:** Supabase project → secrets → run workflows (Phase 1b); then Phase 2.
