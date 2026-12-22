# Decisions

Only entries marked **Approved** are decisions. Everything else is a proposal.
To approve, change `Status: Proposed` to `Status: Approved (your name, date)` — or tell
Claude "approve D-00X".

---

## D-001 — Historical training source: OpenFootball, EPL from 2010-11
Status: Proposed
16 complete seasons (6,080 matches) + the current season, CC0 licence, no key needed.
Well above the brief's 1,000-match / 300-held-out targets. Football-data.co.uk is **not**
used (its fair-use terms restrict commercial/AI use).

## D-002 — Repair the 2019-20 date error instead of dropping those matches
Status: Proposed
66 matches are dated a year early in the source. The rule shifts them +1 year and logs
each repair. Alternative: exclude them until verified against Football-Data.org.
Recommendation: repair (the rule is narrow and every repair is auditable).

## D-003 — Do not publish live forecasts until current-season results are complete
Status: Proposed
OpenFootball is missing 90 results from this season (Matchdays 6–14). Ratings built
without them would be stale by ~3 months. Recommendation: live forecasts require
API-Football results through the last completed matchday; until then Soren abstains.

## D-004 — API-Football plan
Status: **Decided by Dan (2026-12-12): no paid plan.** See D-010.
Evidence: the Free key works (100 requests/day) but refuses the current season
("Free plans do not have access to this season, try from 2022 to 2024."). API-Football
therefore cannot supply live data. It stays configured but unused for the current season.

## D-005 — Database layout and access
Status: Proposed
Supabase Postgres; all tables in a private `soren` schema; app connects as `soren_app`
(no delete rights, insert-only on the ledger); migrations run with the admin connection
string. Use Supabase's **session** pooler or direct connection string.

## D-006 — Phase plan (one phase at a time, each needs approval)
Status: Proposed
Full detail, owners and exit checks: `PLAN.md`.
1. Foundation & historical pipeline — **built this session, awaiting review**
1b. Provider access — needs: Supabase project, API-Football key, Football-Data.org token
2. Quant engine — league-frequency, Elo, Dixon-Coles; walk-forward backtest; evaluation report
3. Live data — API-Football fixtures/results, Football-Data.org cross-check, live forecast publication
4. Research — Scout/Skeptic/Synthesis with one search-enabled LLM (model, tools and price verified at that time), daily AI spend cap
5. Telegram bot (allowlisted) + scheduled workflows + resolution + evaluation loop
6. End-to-end test & private beta
7. Optional read-only Polymarket adapter

## D-007 — LLM provider for research
Status: Deferred to Phase 4
Model availability, search-tool support and pricing will be verified on the day of
implementation, not assumed.
Candidate raised by Dan (2026-12-12): **Grok API**, for its access to posts on X (fast
injury/lineup/manager news). Proposed rules if chosen:
- Research only. Grok never sets probabilities or match results.
- A social-media post is a *lead*, not a fact. The Skeptic marks it "unconfirmed" until a
  credible source (club, league, established outlet) confirms it; reports show which.
- Every claim keeps its source link and time; posts are treated as untrusted text.
- Daily AI spending cap in code; X/Grok terms of use checked before building.

## D-008 — Timeline
Status: Proposed
13 Dec: Phases 1–2 done (data, models, backtest report). First fully automatic matchday:
Matchday 16 on 19 Dec 2026 (date from OpenFootball; confirm with API-Football). Doing the
whole loop by 13 Dec would mean skipping testing, which the brief rules out.

## D-009 — Second source for checking results
Status: **Decided by Dan (2026-12-12, in chat): "approve football-data.co.uk".**
Football-Data.org was paused (browser safety warning, 2026-12-12). Results must still be
checked by a second source before Soren scores itself. Proposal: in Phase 3, Claude
researches 2–3 alternatives (official or established data providers only; licence,
reliability and price checked and written up) and Dan picks one. Until then, results are
single-source and labelled so. Social media is never used for results.

Decision: football-data.co.uk season CSVs (free, no key) confirm results. Checked live on
2026-12-12 (providers-check run 48993151589): 140 results for 2026-27, the same count as
FPL, latest 2026-12-06, 20 teams. Its rows are stored as observations only and never
change a fixture. A disagreement between sources fails the health check, so a person
decides. Betting-odds columns are ignored and never stored.
Note: forecasts are scored as soon as FPL has the result, because the second source lags
by up to a week. Each result is labelled "one source so far" until it is confirmed.
This differs from the original wording above, which asked for confirmation before
scoring.

## D-010 — No paid services during testing
Status: **Decided by Dan (2026-12-12, in chat):** "I don't want us to pay for anything."
Every data source, model and tool must be free while Soren is being tested. Do not
propose paid plans; look for free, reliable alternatives first and say plainly when none
exists. (The $30/month cap in the brief does not apply until this is revisited.)

## D-011 — Current-season data from the official FPL feed
Status: **Approved by Dan (2026-12-12, in chat)** — verified live the same day: 20 teams,
380 fixtures, 140 finished with scores (gameweeks 1–14).
Fantasy Premier League's public feed (official Premier League game backend): free, no key,
no sign-up; all current-season fixtures, UTC kickoff times and final scores. Caveats: not a
formally documented API (validated defensively), terms to re-check before any commercial
use. Plan: verify with `providers-check`, then build the current-season importer on it.
Research models (D-007) must also be free under D-010.

## D-012 — Start Phase 2 (statistical engine & backtest)
Status: **Approved by Dan (2026-12-12, in chat):** "approve Phase 2".
Scope as in `PLAN.md` Phase 2. Free tools only (D-010): penaltyblog is MIT-licensed.

## D-013 — Branching: `main` + pull requests
Status: **Requested by Dan (2026-12-12, in chat):** "why don't you give me PR? we don't
have main". `main` created from an empty initial commit; work arrives through pull
requests that Dan reviews and merges. After the first merge, `main` becomes the default
branch (scheduled workflows run from the default branch).

## D-014 — Start Phase 3 (live forecasts and automatic scoring)
Status: **Approved by Dan (2026-12-12, in chat):** "approve Phase 3".
Phase 2 is done. The models clearly beat the baseline on 4,575 past matches
(`reports/evaluation_en.1.md`, as of 2026-12-12). Proposal for Phase 3:
- **Daily forecast job** (GitHub Actions, free). It forecasts every fixture in the next
  7 days with all three models and stores each forecast in the ledger as `kind='live'`.
  The database stamps the time and rejects anything at or after kickoff. A new revision
  is written only when the inputs change, such as a new result elsewhere or a moved
  kickoff.
- **Abstain when the data is stale** (replaces the API-Football wording of D-003): no
  live forecast if the last FPL sync is older than 36 hours, or if any match before the
  cutoff is still missing its result.
- **Automatic scoring**: when FPL shows a final score, record a resolution, then score
  every forecast for that match (Brier, log loss, RPS). Postponed matches void their
  forecasts. Until D-009 adds a second free source, a result is labelled
  "single source (FPL)".
- **No publishing yet.** Forecasts are stored and visible in reports; Telegram is
  Phase 5. The models are unchanged from v0.1.0, and Soren still never says "bet".
- **Target:** Matchday 16 (from 19 Dec 2026), forecast before kickoff and scored
  automatically afterwards. Free services only (D-010).
Implementation notes (2026-12-12, made while building; no change to the intent):
- A match counts as "still missing its result" 6 hours after kickoff, not 3. FPL marks a
  match finished only after bonus points are confirmed.
- Forecasts run inside the existing twice-daily `sync-current` workflow (07:17 and 22:47
  UTC), right after results are downloaded, rather than in a separate daily workflow.
- Postponed matches get no resolution at all. FPL shows a postponement by removing the
  kickoff time; Soren then marks the fixture `postponed`, and it returns to `scheduled`
  when it gets a new date. The match is forecast again before the new kickoff and scored
  then.
- When the data is stale, an existing forecast is left standing, because it was made
  before kickoff on fresh data. A fixture with no forecast gets a stored abstention.

## D-015 — Backend hardening before any front end
Status: **Approved by Dan (2026-12-12, in chat):** "approve backend hardening".
Dan's rule: the backend must be solid before a front end or Telegram bot. Scope:
1. Failure alerts: a health check fails the run when forecasts or data are stale; a
   failed scheduled run opens (or comments on) a GitHub issue, so Dan gets an email.
2. Second free results source (D-009): research options; Dan picks one.
3. Weekly backup of the ledger and the fixtures (free, kept as a GitHub artifact).
4. Make sure the free Supabase project is not paused for inactivity.
Exit check: Matchday 16 (19–21 Dec) runs unattended, with no missed forecasts.

## D-016 — Betting-market odds as an evaluation yardstick only
Status: **Approved by Dan (2026-12-13, in chat):** "approve D-016 and D-021". Under
D-021, market prices are also used in stage 2 to compare with Soren's forecasts (paper
positions); they are still never a model input.
Every reference project measures itself against the betting market's closing odds,
which are the strongest public forecast (see `docs/REFERENCES.md`). football-data.co.uk
already includes them in the free file we download, but Soren currently drops them.
Proposal:
- Store the closing average odds for finished matches, converted to probabilities with
  the margin removed, as a **reference forecaster** in evaluation reports.
- Odds are **never** a model input and are never shown before kickoff. Soren never
  suggests a bet. No wagering or wallet features (brief, unchanged).
- Report: Soren vs the market on the same matches (RPS, Brier, log loss, calibration),
  with a paired bootstrap interval.
Why: it tells us honestly how good Soren is, and whether a future model change narrows
the gap. Free (D-010).

## D-017 — Private MVP: read-only Telegram bot
Status: **Approved by Dan (2026-12-12, in chat):** "approve D-017 and D-018".
Chat in plain language was added by D-019; the commands stay as the no-AI fallback.
A thin slice of Phase 5, so Dan can use Soren from his phone this weekend. Full detail
in `BUILD_PLAN.md`.
- Commands `/today /match /performance /status /sources /help`, answered only from the
  database through fixed templates. **No LLM, no new data source, no model change.**
- Morning briefing after the 07:17 UTC run, sent once. Off until the repository variable
  `TELEGRAM_ENABLED=1`.
- Only Telegram user ids in the secret `TELEGRAM_ALLOWED_USER_IDS`. Others get only
  their own id.
- Runs on GitHub Actions every ~10 minutes (free; the repo is public). Replies may take
  up to about 10 minutes.
- Public logs never show message text, user ids or the token.
- New migration `0004_telegram` (offset, allowlist mirror, sent-message log).
- Every message says "statistical forecast, not betting advice"; no odds or picks.
Exit check: Dan gets `/today` on his phone; a non-listed account gets nothing else; the
briefing arrives once; tests and CI green.

## D-018 — More frequent `sync-current` runs, so a dropped GitHub schedule costs little
Status: **Approved by Dan (2026-12-12, in chat):** "approve D-017 and D-018".
GitHub can skip scheduled runs (reported by Aeon's maintainers; see
`research/AGENT_ARCHITECTURE.md`). Run `sync-current` every 3 hours instead of twice a
day. Every step is idempotent, and forecasts get a new revision only when their inputs
change. Free budgets hold: FPL at most 16 of 100 requests a day, football-data.co.uk 8 of
20.

## D-019 — Plain-language chat in Telegram through Bankr's AI service (paid, capped)
Status: **Approved by Dan (2026-12-12, in chat):** "approve Bankr AI for chat, $5 a day".
This is a deliberate **exception to D-010** (no paid services), for chat only.
- **Provider:** Bankr LLM Gateway, `https://llm.bankr.bot` (Anthropic-compatible, per
  Aeon's integration code). Uses Bankr's **LLM key only** (`bk_…`), stored as the GitHub
  secret `BANKR_LLM_KEY`. Bankr's trading and wallet API is never used or stored.
- **Daily cap: $5 (UTC day), enforced in code.**
  - The cost of every call is estimated from its token counts at deliberately high
    prices, logged in `ai_usage`, and summed before each call.
  - At the cap, chat switches to the no-AI replies until midnight UTC.
  - There is also a hard limit on questions per day.
- **The AI never makes numbers.** Soren gives it facts from the database. It may only
  repeat those facts in words.
  - A grounding check rejects any answer containing a number that is not in the facts or
    the question; the plain template reply is sent instead.
  - It never writes probabilities, results or ledger rows, and has no tools.
- **Privacy:** Dan's question and Soren's own numbers are sent to Bankr. Nothing else.
- Only allowlisted Telegram users can trigger a call.

## D-020 — cron-job.org as the clock that starts Soren's workflows
Status: **Approved by Dan (2026-12-13, in chat):** "lets use cron.job pls".
Why: as of 2026-12-13 07:45 UTC, none of Soren's scheduled GitHub workflows had ever
started on its own (zero `schedule` runs since the crons were added on 12 Dec); only
manual runs happened. The cause is not visible from here.
- cron-job.org (free) sends the same "Run workflow" request Dan sends by hand (GitHub's
  `workflow_dispatch` API) on a timer. All work still runs in GitHub Actions; nothing of
  Soren runs at cron-job.org.
- It holds one **fine-grained GitHub token**: this repository only, permission
  **Actions: read and write**, with an expiry date. It cannot change code or read
  secrets. It never gets the database URL, the bot key or the Bankr key.
- Jobs: `telegram-poll` every 10 minutes; `sync-current` every 3 hours at :17 (D-018);
  `backup` Sundays 03:23 UTC. The GitHub crons stay as a second clock; concurrency
  groups stop two copies of a job running at once.
- If the token expires or leaks: revoke it in GitHub (Settings → Developer settings →
  Personal access tokens) and make a new one.

## D-021 — Purpose: decision support for Dan's own Polymarket positions (paper first)
Status: **Approved by Dan (2026-12-13, in chat):** "approve D-016 and D-021". Dan stated the goal in chat: Soren's research should
tell him which positions to take on Polymarket, week in, week out, starting with the
Premier League, and every call should be marked right or wrong so the system learns.
This changes the brief's "not a tipster" line, so it needs Dan's explicit approval.
Proposal, in stages; each stage starts only when the one before has passed:
1. **Measure (needs D-016):** store market prices read-only (bookmaker closing odds from
   football-data.co.uk; Polymarket match prices when they exist), and score Soren
   against them. No suggestions yet.
2. **Paper signals:** before kickoff, record where Soren's probability differs from the
   market price by more than a set margin, as a timestamped, append-only "paper
   position" with the price at that moment. Every one is scored after the match, wins
   and losses alike, in `/performance` and a report. Nothing is staked.
3. **Live signals for Dan:** only if the paper record shows an edge over at least a
   pre-set number of signals (to be fixed before stage 2 starts, e.g. 200), with a
   confidence interval that excludes zero after costs. Proposed bar (from Bankr's
   review, 2026-12-13): mean closing-line value above zero with t ≥ 2.5 over 200–300
   paper positions, log loss better than the market's on the same matches (paired
   test) and a calibrated reliability plot. Profit alone does not count. The exact
   rule, threshold, stake and count are written and versioned before stage 2 starts. Then the bot shows the signal,
   the price, Soren's estimate and the paper record. **Dan places any bet himself.**
- Never built (brief, unchanged): automatic betting, wallet access, deposits, keys to
  any betting or trading account.
- The AI reads news and explains (Phase 4); the probabilities come from the statistical
  models. News can only change a number through a tested model input.
- As of 2026-12-12 the backtest shows Soren clearly better than the baseline, but it has
  not been compared with market prices; simple models usually trail closing odds.

## D-022 — Use FPL's provisional full-time score after 6 hours
Status: **Approved by Dan (2026-12-13, in chat):** "Approve it".
Found on 2026-12-13 18:08 UTC (sync run 49144822706): FPL still marked four matches of
12 Dec as `finished_provisional` (90 minutes, scores shown) but not `finished` more than
24 hours later, so Soren stored no result, scored nothing and abstained on new matches.
- A match counts as finished when FPL says `finished`, or when it says
  `finished_provisional` with 90+ minutes and integer scores and kickoff was more than
  6 hours ago.
- Each use is recorded as a data-quality issue `provisional_result_used` (flagged).
- If FPL later finalises a different score, the fixture is updated (flagged
  `score_changed`) and a new resolution supersedes the old one; forecasts are scored
  again. Nothing in the ledger is edited.

## D-023 — Polymarket price collector (read-only), compared with Pinnacle
Status: **Approved by Dan (2026-12-13, in chat):** "approve D-023". Stage 1 of D-021 (measure only).
Why: the first market comparison (2026-12-13 19:55 UTC, NOTES part 18) showed the sharp
bookmaker beats every Soren model, so Soren's own numbers are not a source of bets. The
question worth testing is whether **Polymarket's prices lag Pinnacle's** (line-ups, late
news, thin markets). That needs Polymarket prices stored over time.
- **Source:** Polymarket's public read endpoints only: the Gamma API (find Premier League
  events and markets, outcomes, resolution rules) and CLOB reads (order book, price).
  No account, no key, no login. **No order, wallet, signing, bridge or deposit code.**
  Endpoint shapes are from `research/DATA_PROVIDERS.md` [V] (2026-02-19) and are checked
  by a first discovery run before anything is stored. API text is untrusted data.
- **Linking:** each market is linked to a stored fixture by an explicit name table (like
  the other providers). An unknown name or an unclear market is reported and skipped,
  never guessed. Each market's resolution rule is stored word for word, with a check
  that it settles on the 90-minute result; any other rule is flagged and not compared.
- **What is stored (append-only, new migration):** for each home / draw / away outcome:
  best bid, best ask, midpoint, money available near the best price, last trade, time
  seen. Snapshots about 24 hours before kickoff, about 3 hours before, after line-ups
  (about 1 hour before), about 5 minutes before, and at kickoff.
- **Clock:** a new workflow started every 15 minutes by cron-job.org (D-020); it only
  calls Polymarket when a match is inside one of those windows. Request budget per run,
  as for every provider.
- **Sharp reference (free):** Pinnacle's pre-round and closing prices from
  football-data.co.uk (already loaded weekly for D-016); the closing price appears a
  few days after the round. No paid odds feed (D-010).
- **Report:** per match and per snapshot, Polymarket vs Pinnacle closing (gap in
  probability points, with Polymarket's spread and fees as published at the time), and
  Polymarket vs results (log loss). Plain summary in the bot.
- **Not in this decision:** paper positions (D-021 stage 2, needs its own written rule),
  any suggestion to Dan, other competitions.
- **Cost:** free (public API; GitHub Actions minutes on a public repo).
- **Done when:** Matchday 16 (19–21 Dec) is collected unattended, every Polymarket EPL
  match market is linked or reported, and the first report runs once Pinnacle's closing
  prices for that round are published.
- **Before Dan uses Polymarket himself** he checks it is allowed where he lives;
  Soren only reads public prices either way.

## D-024 — Read Polymarket's past match prices (read-only) and compare with bookmakers
Status: **Approved by Dan (2026-12-13, in chat):** "approve D-024". Extends D-023 (D-021
stage 1, measure only).
Found 2026-12-13 (probe run 49168278924): Polymarket's Data API v2
(`data-api.polymarket.com/v2/prices-history`) returns past prices for closed EPL match
markets back to 15 Aug 2025. Detail depends on age: 1 minute (last week), 5 minutes
(weeks), 3 hours (last season). The last point of a range can be the settled price, so
only points before the listed start are used.
- **What is stored (append-only, new migration):** for every past EPL match on Polymarket,
  for home win / draw / away win, the price at about 24 h, 3 h and 1 h before kickoff and
  the last price before the start, with the time of the point actually returned (older
  matches give older points; the report shows how old).
- **Linking:** as D-023: exact team names (aliases added only from names the API shows).
  The stored fixture must have finished, Polymarket's start must be within 15 minutes of
  Soren's stored kickoff, and Polymarket's settlement must agree with the stored result.
  Anything else is reported and skipped, never guessed. A price is used only if its whole
  time bucket ended before the start (no price from after kickoff).
- **Comparison:** Polymarket (three prices scaled to sum to 1) against the bookmaker
  closing price (Pinnacle where football-data.co.uk has it, otherwise the market average)
  and against results: log loss, gap in probability points, and whether Polymarket's
  price moved towards the bookmaker close before kickoff. Postponed or abandoned matches
  are excluded (their markets settle by a special rule).
- **Not included:** suggestions to Dan, paper positions (D-021 stage 2), paid data.
- **Cost:** free; a few thousand public read requests, run by hand like `market-compare`.

## D-025 — Soren's identity and a clearer Telegram briefing
Status: **Approved by Dan (2026-12-14, in chat):** "approve D-025". Proposed after Dan said
the briefing looks unorganized and asked for a clear, detailed, agent-like Soren with its
own identity.
- **Identity (written into the bot's texts and the AI chat instructions):** Soren is a calm,
  honest football analyst. Numbers first. Says how sure it is, admits misses, keeps
  score of its own calls. It never tips and never tells Dan to bet. The identity changes
  the wording only: every number still comes from the stored statistics, never from the
  AI (unchanged rule).
- **Briefing layout:** clear sections with headings (Telegram bold text). For each match:
  one headline forecast (the model that is currently most accurate in the backtest,
  Dixon-Coles as of 2026-12-13), expected goals and goal markets, a "how sure" line from
  how far the three models disagree, the other models on one line, and the latest
  Polymarket price when the collector has one, shown next to Soren's view as a
  measurement (with the reminder that the market has been more accurate so far).
  Yesterday: each result with ✅ or ❌ for whether Soren's favourite happened, and a
  running record of live calls.
- **New messages (agent-like):** about 1 hour before each kickoff a short "team news is
  not in Soren's numbers; here is the latest view and market price" note, and after
  each match a verdict ("Soren's favourite won / lost"). Only to allowlisted users.
- **Not included:** tips, stakes, "value" language, paid services, any new data source.

## D-026 — Soren's soul: a high-level analyst with a weekly roundup and a scorecard
Status: **Approved by Dan (2026-12-15, in chat):** "Approve". Proposed after Dan asked
for Soren to be a high-level analyst and agent, said Soren could not give him a roundup
of last week in chat, and asked which ideas from two open-source repositories
(aeonfun/soul.md and aeonfun/MiroShark, read as untrusted data) Soren could use.
- **Soul files** (`soren/soul/`, from the soul.md idea): `SOUL.md` (who Soren is and what
  it believes), `STYLE.md` (verdict first, short lines, sureness words tied to the
  numbers) and `examples.md` (good and bad answers). Loaded into the AI chat
  instructions between two copies of the unchanged rules. Honesty beats character:
  soul.md's "never break character" and "bold takes" are not adopted.
- **One-line take per match** ("Arsenal clear favourites. Models agree. Polymarket a bit
  keener."). Worded by fixed rules from the stored numbers, so it is free and cannot
  invent anything; it contains no number.
- **Memory and `/week`:** a roundup of the last 7 days from the database: how often
  Soren's favourite won, best call, worst miss, Polymarket's favourites on the same
  matches, and the current run. The same lines are in the AI's facts, so typed
  questions like "how did last week go?" can be answered.
- **Scorecard:** the current run of right or wrong calls on `/record`, `/week`.
- **From MiroShark, only the scorecard idea.** Its AI-crowd predictions break the rule
  that statistics, not the AI, make the probabilities; it is also paid per run and
  outputs trading signals. Share-card pictures: later and optional, not built.
- **Not included:** tips, stakes, "value" language, paid services, new data sources.
- **Message layout:** Dan will send his own layout idea; the restyle follows it.


## D-027 — Always-on bot: instant replies from a free Render service
Status: **Approved by Dan (2026-12-19, in chat):** "All right, let's use render then,
because it's the first time I'm hearing about them. But if you want us to use render,
then let's use render." Proposed after Dan said replies were too slow and asked: "I
message him, he replies me", without waiting for the 10-minute GitHub job. Google Cloud
Run was considered first; it needs a billing account with a card, so Render (no card)
was chosen.
- **How:** a small always-on web service on Render's free plan. Telegram pushes each
  message to it (a "webhook") and Soren answers within seconds, using exactly the same
  code, allowlist, commands and $5/day AI cap as before.
- **Security:** Telegram must send a random secret (made by Render, never in the
  repository) with every message, or the service refuses it without reading it. Only
  two addresses exist: the message address and a `/health` page that says "ok". Bodies
  are size-capped and validated. Logs hold counts and error types only, never text.
  The service uses the same least-privilege `soren_app` database login as GitHub.
- **Free-plan limits (Render's own documentation, read 2026-12-19):** 750 free hours a
  month (enough for one service all month), no card needed; the service sleeps after
  15 minutes without traffic and takes about a minute to wake; Render says the free plan
  is not for production. A cron-job.org timer opens `/health` every 10 minutes to keep
  it awake.
- **Unchanged:** the GitHub `telegram-poll` job still sends pre-match notes and verdicts
  every 10 minutes; while the webhook is on, it stops fetching messages (Telegram allows
  only one reader) and finishes in seconds.
- **Fallback:** the manual `telegram-webhook` workflow ("delete") hands messages back to
  the 10-minute job, e.g. if Render is down. Restarting the Render service takes them
  back.
- **Not included:** any paid plan, trading, wagering or wallet functions.

## D-028 — Paper positions: "if I had placed this on Polymarket" (rule for approval)
Status: **Approved by Dan (2026-12-22, in chat): "Approve paper rule"**, for the rule
exactly as written below. He approved the idea on 2026-12-21 ("go with injury news, paper
positions, none-deleted record and rest days, all of them").
Built note: Soren's stored Polymarket prices exist only at the 24 h / 3 h / 1 h / close
windows, so a stored price under 30 minutes old is rare. The entry price is therefore read
once from Polymarket's public order book when `/paper` arrives, stored with its snapshot,
and then used. If that read fails, a stored price is used only if it is under 30 minutes
old; otherwise the position is refused. At most 20 positions per 24 hours. Results are
worked out when shown, so no row is ever changed (migration 0010).
- **Paper only.** No money, no wallet, no orders. Soren never connects to a Polymarket
  account. Positions are rows in Soren's database, append-only like the forecast ledger.
- **Who opens a position:** Dan, with a bot command before kick-off, e.g.
  `/paper Arsenal win 10` (outcome and a paper stake in dollars, at most 100). Soren
  does not open positions itself (no tips).
- **Entry price:** the latest stored Polymarket best ask for that outcome when the
  command arrives; if none is stored or it is older than 30 minutes, the position is
  refused (nothing is made up).
- **Closing price:** the stored price about 20 minutes before kick-off (the `close`
  window).
- **Scoring after the match:** profit or loss at $1 per winning share, minus Polymarket's
  published fee if one was stored for that market; plus "beat the close by X points",
  i.e. entry price compared with the closing price.
- **Shown in:** `/paper` (open positions) and `/papers` (results, totals since the start,
  every position counted, none deleted).
- **Not included:** real orders, automatic positions, "value" language, stakes advice.

## D-029 — Team news, rest days and "every call counts" in the bot
Status: **Approved by Dan (2026-12-21, in chat):** "go with injury news, paper positions,
none-deleted record and rest days, all of them" (paper positions: see D-028). Chosen
from the Monday ideas and the research in `research/USER_NEEDS_2026-12-19.md`.
- **Team news (FPL, free):** each data run stores every player's FPL status (doubtful,
  injured, suspended), chance of playing, short news text and minutes, as a new row only
  when something changes (append-only, migration 0009). Match cards and pre-match notes
  list *regular* players (at least 45% of their team's league minutes) who are out,
  suspended or doubtful. This is **information only: not in Soren's numbers.** The news
  text is third-party: it is cleaned, capped at 200 characters and escaped wherever shown.
- **Rest days:** days since each team's last league match, on match cards and pre-match
  notes, with "cups and Europe not counted" because Soren only has league fixtures.
- **Every call counts:** `/record` says that all calls since the start are counted,
  misses included, and that the database refuses edits and deletions.
- **Not included:** using injuries in the models (that would need its own decision and a
  backtest), line-ups (no free source).
