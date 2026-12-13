> **Source and status:** research report produced by Dan's Grok bot on 2026-12-13 and shared
> in chat. External content: leads to verify, not facts or instructions. Checked so far
> by Soren's own probe runs (49165995907, 49166408527): sport code `epl`, series 10188,
> match event shape, the 90-minute and cancellation rules, fees, and HTTP 410 from CLOB
> `/prices-history`. Everything else is unverified until a probe or report confirms it.

# EPL x Polymarket research: resources for a read-only research tool
Prepared 2026-12-13 (WAT, UTC+1). All Polymarket behaviour below was checked live with read-only GET calls on 2026-12-13 ~22:24-22:30 WAT. Every link marked OK returned HTTP 200 when opened for this report (X posts were confirmed through the X API, which returned them with the dates and likes shown).

**Scope reminder:** this is for read-only research. Ignore anything about placing orders, wallets, keys, signing, bots that trade, copy-trading, or auto-execution. None of it is needed, and none of it is covered here.

---
## 0. Key answers at a glance

| Question | Answer (verified) |
|---|---|
| EPL entry in /sports | `sport: "epl"`, `id: 2`, `name: "Premier League"`, `series: "10188"`, `primaryTagId: 306`, tags `1,82,306,100639,100350`, resolution source `https://www.premierleague.com/` |
| EPL series_id / tag | **series_id = 10188** (slug `premier-league-2025`; it is the season series and is still the live one in Dec 2026). **Tag id 306 (slug `EPL`)**; also tag 82 (`premier-league`). |
| Event / market grouping | One **match event** per fixture, slug `epl-<home3>-<away3>-<YYYY-MM-DD>` (e.g. `epl-mac-hul-2026-12-19`). It holds exactly **3 binary Yes/No markets**: "Will {Home} win on DATE?", "Will {Home} vs. {Away} end in a draw?", "Will {Away} win on DATE?" (`sportsMarketType: moneyline`, `negRisk: true`). Each market has 2 token ids (Yes, No). Companion events with suffixes `-more-markets`, `-total-corners`, `-halftime-result`, `-first-to-score`, `-exact-score`, `-player-props` hold everything else. |
| Historical prices | **CLOB /prices-history is dead (HTTP 410 since 2026-12-11).** Use **Data API v2:** `GET https://data-api.polymarket.com/v2/prices-history?token_id=<id>&as_of=<unix_sec>` (point in time) or `&start=&end=&bucket_seconds=` (range, max 15 days) or `&interval=max|all|1m|1w|1d|6h|...`. Works on resolved markets (tested). |
| Resolution rule | **First 90 minutes of regular play plus stoppage time** (no extra time). Primary source: premierleague.com; fallbacks Flashscore, then Sofascore, then credible reporting. See section 1.4. **Watch the postponement clause: if the game is cancelled or does not start by (kickoff date + 2 days) 11:59 PM ET, the Win markets resolve "No" and the Draw market resolves "Yes".** |
| Fees | Sports taker fee = **fee = shares x 0.05 x p x (1 - p)**, takers only, makers pay 0, 15% of fees rebated to makers. Per-market `feeSchedule` on Gamma confirmed: `{rate: 0.05, exponent: 1, takerOnly: true, rebateRate: 0.15}`. Reading data is free. |
| Rate limits (public reads) | Gamma: 4,000 req/10s general, `/events` 500/10s, `/markets` 300/10s. CLOB: `/book`, `/price`, `/midpoint` 1,500/10s each; `/books`, `/prices`, `/midpoints` 500/10s. Data API v2: `/v2/prices-history` 200/10s (800/10s for all /v2). Cloudflare throttles (delays) rather than rejecting. |
| Biggest gotchas | (1) CLOB prices-history is retired. (2) Fine-grained history expires: 1-minute data lasts at least 7 days, 5-minute at least 60 days, 30-minute at least 90 days. **Record what you need soon after the match if you want minute data.** (3) Books are **cleared at the listed start** (`clearBookOnStart: true` on all EPL markets seen), so "price at kickoff" is the last pre-start price, not an in-play price. (4) Resolved markets return "No orderbook exists" from /book and /midpoint, so history must come from the Data API. (5) Pinnacle has no public API (closed July 2025) and football-data.co.uk stopped including Pinnacle odds. |

---
## 1. Polymarket prices for EPL matches (most important)

### 1.1 Finding EPL match markets with the Gamma API

**Official docs (Polymarket):**
- Sports metadata (`GET /sports`): https://docs.polymarket.com/api-reference/sports/get-sports-metadata-information  (OK)
- Valid sports market types (`GET /sports/market-types`): https://docs.polymarket.com/api-reference/sports/get-valid-sports-market-types  (OK)
- List events (filters, response schema, includes `gameId`, `clearBookOnStart`, `score`, `live`, `ended`, `sportsMarketType`): https://docs.polymarket.com/api-reference/events/list-events  (OK)
- Prices and order books concepts: https://docs.polymarket.com/market-data/prices-order-books  (OK)
- Live sports scores websocket (public, no auth; score/period/elapsed per match slug): https://docs.polymarket.com/api-reference/wss/sports  (OK)

**What I saw live (own read-only calls, 2026-12-13):**
1. `GET https://gamma-api.polymarket.com/sports` returned 497 entries (HTTP 200). The EPL entry:
   `{"id":2,"sport":"epl","name":"Premier League","ordering":"home","tags":"1,82,306,100639,100350","primaryTagId":306,"series":"10188","resolution":"https://www.premierleague.com/"}`
   (Careful: other leagues with "premier" in the name exist, e.g. Dhaka Premier Division cricket, Lanka/Indian Premier League cricket. Match on `sport == "epl"`.)
2. Upcoming events: `GET https://gamma-api.polymarket.com/events?series_id=10188&closed=false&limit=40&start_date_min=2026-12-10T00:00:00Z&order=startDate&ascending=true`
   - **Add `Accept-Encoding: gzip` (curl `--compressed`) when `limit` is above 50.** Without it the API answers `{"error":"gzip_required"...}`.
   - Responses are large (about 4.9 MB for 40 events because of the 50-market "More Markets" events). Filter client-side or use the main-event slug directly.
   - Tag filter works the same way: `tag_id=306` (not separately tested; series_id was).
3. A main match event, `GET /events?slug=epl-mac-hul-2026-12-19` (id 1545212): "Manchester City FC vs. Hull City AFC", `startTime: 2026-12-19T15:00:00Z` (this is kickoff; `startDate` is just when the market was created), `gameId: 90114221`, `seriesSlug: premier-league-2025`, `eventWeek: 16`, `negRisk: true`, `version: "v2"`, tags `sports, games, soccer, premier-league, EPL`. Three markets:
   - `epl-mac-hul-2026-12-19-mac` "Will Manchester City FC win on 2026-12-19?" (groupItemTitle "Manchester City FC"), outcomePrices ["0.805","0.195"], bestBid 0.80 / bestAsk 0.81
   - `epl-mac-hul-2026-12-19-draw` "Will ... end in a draw?" (groupItemTitle "Draw (Manchester City FC vs. Hull City AFC)"), ["0.125","0.875"]
   - `epl-mac-hul-2026-12-19-hul` "Will Hull City AFC win ...?"
   - Sum of the three Yes prices was about 1.0 (negRisk set), so they can be read as home/draw/away probabilities.
   - **The array order is not guaranteed to be home, draw, away** (it was mac, draw, hul here, but for finished matches I saw draw in the middle and the away team last in other orders). Identify the outcome by `slug` suffix (team abbreviation or `-draw`) or `groupItemTitle` (it starts with "Draw"), not by index.
   - Token ids: `clobTokenIds` is a JSON-encoded string (a string, not an array). `[0]` = Yes token, `[1]` = No token. This market was a Protocol V2 market and also exposed `positionIds` (same values here). Official docs say to use `positionIds` for V2 markets and `clobTokenIds` for CTF markets, so read whichever is present.
4. "More Markets" event (50 markets) holds spreads, totals, team totals, first-half lines, both teams to score. Other companion events: Total Corners (18), Halftime Result (3), First Team to Score (3), Exact Score (37), Player Props.
5. Finished matches: the same event now shows `ended: true`, `score: "2-1"`, `period: "VFT"`, `finishedTimestamp`, `closed: true` and `outcomePrices` of ["1","0"] on the winning market (example: `epl-cry-mun-2026-12-13`, Crystal Palace 2-1 Man United). `closed=true` events are returned by `events?series_id=10188&closed=true&order=startDate&ascending=false`.
6. Public web page for the same event (OK): https://polymarket.com/event/epl-mac-hul-2026-12-19

**Flags:** Gamma docs are official; the /sports and /events results above are my own calls and are a snapshot. The season series id ("premier-league-2025") could change when a new season is created, so re-read /sports at the start of each season.

### 1.2 Reading prices with the CLOB API (current, no auth needed for reads)

Official docs: https://docs.polymarket.com/market-data/prices-order-books (OK). Live checks on token `9180321953...389440` (Man City Yes):
- `GET https://clob.polymarket.com/book?token_id=<id>` returned bids/asks, `timestamp`, `hash` (the book `hash` field becomes an empty string on 2026-12-29; use `epoch`/`seq` instead, per the changelog).
- `GET /price?token_id=<id>&side=BUY` returned `{"price":"0.8"}`. `GET /midpoint?token_id=<id>` returned `{"mid":"0.805"}`. `GET /spread?token_id=<id>` returned `{"spread":"0.01"}`. Batch forms `/books`, `/prices`, `/midpoints` exist (rate-limited separately).
- **For resolved markets /book and /midpoint return `{"error":"No orderbook exists for the requested token id"}`.** So you cannot read a finished match from the CLOB. Use the Data API v2 below.
- Tick size for these EPL markets: `orderPriceMinTickSize: 0.01`.

### 1.3 Historical prices after the match (price 24h before kickoff, at kickoff)

**OUT OF DATE WARNING:** every older tutorial, bot and X post that calls `GET clob.polymarket.com/prices-history?market=<token>&interval=...&fidelity=...` or `POST /batch-prices-history` is broken. I called it live: HTTP **410**, body `{"error":"CLOB price history has been retired","migration":"https://data-api.polymarket.com/v2/prices-history"}`. The `market` and `fidelity` parameters no longer exist.
- Official changelog entry, dated 2026-12-11: https://docs.polymarket.com/changelog  (OK)
- Two X posts that flagged it the same day: @BotCookery (2026-12-11, https://x.com/BotCookery/status/2131403724212019289, 0 likes, quotes the changelog) and @VelvetSoul (2026-12-11, https://x.com/VelvetSoul/status/2131358993033408557, 8 likes, "the fix is Data API v2. New parameters, so a host swap is not enough"). Both are summaries of the official note.

**Current method, official docs:** https://docs.polymarket.com/api-reference/markets/get-a-tokens-price-history (OK) and the "Price History" section of https://docs.polymarket.com/market-data/prices-order-books (OK).
- Base: `GET https://data-api.polymarket.com/v2/prices-history`; no auth.
- Parameters (error message from the live API confirms the accepted names): `token_id` (or `tokenId`), `start`, `end` (epoch **seconds**; start inclusive, end exclusive; max span 15 days), `interval` (relative window; `max`/`all` give full life at 12-hour buckets by default), `as_of` (point-in-time), `bucket_seconds` (60 to 86400; minimum 600 for max/all/1m, 300 for 1w), `limit`, `cursor`. Choose **exactly one** of `interval`, `start`, `as_of` (no condition-id filter, token only).
- Response: `{"data":[{"timestamp":<epoch sec>,"price":0.805,"resolution_seconds":60}],"pagination":{...,"next_cursor":...}}`, oldest first. `resolution_seconds: 0` marks an exact tick. The final point can sit off the bucket grid.
- Retention (official, "floors, not exact horizons"): 1-minute at least 7 days, 5-minute at least 60 days, 30-minute at least 90 days, 3-hour and 12-hour permanent (back to 2022-11-18). A bucket size the store cannot fill returns an **empty/sparse page** (no silent substitution) if you pass `bucket_seconds` explicitly; omit it to get the densest series that exists.

**My live test on resolved EPL matches** (Yes token of the home-win market; KO = event `startTime`):

| Match | Age at test | `as_of` KO | `as_of` KO-24h | Notes |
|---|---|---|---|---|
| epl-cry-mun-2026-12-13 | ~2.4 h | 0.305 (exact tick, res 0) | 0.305 | start/end range around KO returned 126 one-minute points |
| epl-liv-lee-2026-12-12 | ~1.3 days | 0.495 (res 0) | 0.525 | 1-minute grid kept |
| epl-bre-mac-2026-12-05 | ~8.1 days | 0.265 (res **300**) | 0.285 (res 300) | older than 7 days: 5-minute grid only |

- A request like `...&start=<KO-7200>&end=<KO+300>` worked and returned data on 1-minute (recent) or 5-minute (8-day-old) grids. `as_of` is the simplest way to pull "price at T-24h", "T-1h" and "T-0".
- Caveat on the last point: the final point of a KO-minus-2h to KO-plus-5min window can be odd. In 1 of 3 samples (Liverpool v Leeds, a lost Yes market) the last point at KO + 300 s was **0.0** (looks like a post-resolution value, unconfirmed); in the other two it was an ordinary-looking price. **Do not read points after the listed start as pre-match prices; stop your window at the listed start.**
- **Pre-match vs in-play:** all EPL markets observed have `clearBookOnStart: true` (visible in the Gamma event/market JSON and documented in the events schema). Resting orders are cancelled at the listed start, so the price at "kickoff" is the last quote before the cancel and the in-play book is a new, thinner book. The listed start can differ from real kickoff by minutes. Source for the behaviour (not Polymarket-authored): @nataliexbz's order-book recording (2026-11-13, 49 likes, NFL, not EPL): https://x.com/nataliexbz/status/2121273974625587631 . It says 95.85% of $13.4M resting orders were cancelled at start within 1.4 s and that "the listed start is not kickoff". These are her own numbers from NFL markets; the flag name matches Polymarket's official schema, but the figures are unverified.

**Other official-style sources for the same job:**
- Sports websocket for live scores/period/elapsed (useful to stamp the real kickoff): https://docs.polymarket.com/api-reference/wss/sports (OK).

### 1.4 Resolution rules for EPL match markets (quoted from the live market description)

Source: Gamma market `description` for `epl-mac-hul-2026-12-19-mac` (also the -draw market), fetched 2026-12-13. Official Polymarket text, per market, visible on https://polymarket.com/event/epl-mac-hul-2026-12-19 (OK). Key quotes:

> "If Manchester City FC wins, this market will resolve to "Yes". Otherwise, this market will resolve to "No"."
> "This market refers only to the outcome within the first 90 minutes of regular play plus stoppage time."
> "If the game is canceled, does not start by Monday, December 21, 2026, 11:59 PM ET, or is abandoned with no official result by that time, this market will resolve to "No"." (home and away win markets)
> Draw market, same sentence: "...this market will resolve to "Yes"."
> "If this market's outcome was definitively determined under its rules by the listed resolution sources before abandonment, that outcome will stand."
> "If a result is awarded by [date] that determines this market's outcome, this market will resolve based on the awarded result, regardless of the score as played."
> "If the game is replayed or resumed from the point of abandonment and has an official result by [date], this market will resolve based on the completed result."
> "The primary resolution source for this market will be official match information from Premier League (https://www.premierleague.com/). If the governing body or event organizers have not published final statistics within 2 hours of the event's conclusion, data from Flashscore may be used; if Flashscore data is unavailable, data from Sofascore may be used; if neither is available, a consensus of credible reporting may be used. Revisions to officially declared final scores made after market resolution will not be accounted for... If no acceptable data is available within 24 hours of the event's conclusion, this market will resolve to "No"."

Takeaways for the tool:
- Settles on the **90-minute result including stoppage time; extra time and penalties are not applicable** in league games anyway.
- **Postponed games:** the deadline in these markets is kickoff date + 2 days at 11:59 PM ET (Dec 19 game: Dec 21). If the game is not played by then, **both win markets pay "No" and the draw market pays "Yes".** So a postponement settles as a "draw" in these markets. Exclude postponed matches from any prediction-accuracy dataset, and keep `ended`, `score` from Gamma as a check.
- **Possible out-of-date / inconsistent documentation:** the concept page https://docs.polymarket.com/concepts/last-fair-market-price (OK) says markets can resolve at a "last fair market price" for cancelled or long-postponed games, and says older markets may still say 50-50. The live EPL markets I read use the Yes/No-by-outcome rule above instead. The market's own text decides; read it per event.
- Rules text is created per event, so re-read `description` for each match rather than assuming.

### 1.5 Fees and rate limits (official)

- **Fees:** https://docs.polymarket.com/trading/fees (OK). Formula `fee = C x feeRate x p x (1 - p)`, C = shares, p = price. "Sports, including NFL and college football": taker rate **0.05**, maker 0. Peak about $1.25 per 100 shares at p = 0.50, so about $0.79 at p = 0.80 for 100 shares. Makers are never charged. Only takers pay.
- Rebates: https://docs.polymarket.com/programs/maker-rebates (OK); the per-market `feeSchedule.rebateRate` is 0.15 (15% of collected taker fees).
- **Changed recently (flag):** the sports taker rate went from 0.03 to 0.05 and the sports maker rebate from 25% to 15% on 2026-07-10 (changelog entry "Sports taker fee and maker rebate update", https://docs.polymarket.com/changelog). Any article/post quoting 0.03 or 25% is out of date. The Help Center fees page (OK, dated July 10, 2026) also says Sports 0.05 / 15%: https://help.polymarket.com/en/articles/13364478-sports-markets . That Help Center page's other categories do not match the docs page exactly (e.g. Politics 0.04 vs docs 0.01/0.05), so use docs.polymarket.com for anything outside sports.
- For research, fees only matter if you model realised returns. Read-only price collection costs nothing.
- **Rate limits:** https://docs.polymarket.com/api-reference/rate-limits (OK). Cloudflare, IP-based, throttled (queued) not rejected. Gamma 4,000/10s general, `/events` 500/10s, `/markets` 300/10s. CLOB `/book`, `/price`, `/midpoint` 1,500/10s each, `/books`, `/prices`, `/midpoints` 500/10s, general 9,000/10s. Data API v2 all routes 800/10s, `/v2/prices-history` **200/10s**. (The Data API v1 retired 2026-11-02, so v1 URLs in old posts will fail.)

### 1.6 Open-source code, datasets and dashboards

| Resource | What it is | X post | Original source | Status |
|---|---|---|---|---|
| **Jon-Becker/prediction-market-analysis** | Parquet dataset of Polymarket + Kalshi **market metadata and trades** (36 GiB compressed, downloaded via `make setup` from Cloudflare R2), indexers to collect more, analysis scripts. Not football-specific; you would filter on the EPL series or slug. | @recogard 2026-11-21 (123 likes) https://x.com/recogard/status/2124239167928606988 ; @recogard 2026-12-10 (338 likes) https://x.com/recogard/status/2131119232339542024 ; @jasperbellx 2026-12-04 (129 likes) https://x.com/jasperbellx/status/2128836632631496921 | https://github.com/Jon-Becker/prediction-market-analysis (OK; README read) | Someone's own project, not official. **The README lists trades and market metadata, not order books.** @VujuOnX (2026-11-29, https://x.com/VujuOnX/status/2126850851063095325) calls it "order books, minute-by-minute price history" which the README does not say. I could not see how recent the data cutoff is, so check before relying on it for Dec 2026. |
| evan-kolberg/prediction-market-backtesting | Backtesting framework (NautilusTrader-based). Trading-simulation oriented. | Listed by @AKhomssi 2026-12-11 (15 likes) https://x.com/AKhomssi/status/2131362865135202341 (t.co link resolves to this repo) | https://github.com/evan-kolberg/prediction-market-backtesting (README loaded) | Unofficial. Ignore anything about live execution. Did not check soccer support. |
| ent0n29/polybot | Trader behaviour analysis / paper trading | same @AKhomssi post | https://github.com/ent0n29/polybot | Mostly about wallets and trading. **Ignore for this project.** |

- **Gap, stated plainly:** I did **not** find an open-source repo or public dashboard dedicated to collecting Polymarket football/EPL prices over time. The practical route is to collect it yourself from Gamma + Data API v2 (cheap, within limits), and to snapshot before the 7-day one-minute window closes.
- Many viral "10 free GitHub repos" threads (@recogard, @AKhomssi, @jasperbellx) are about trading bots and copy-trading. @jasperbellx's own post warns that after an API update "half of the viral lists... are now outdated or completely broken". Treat them as stale unless they use Data API v2.
- A non-X dataset source: Kalshi has comparable EPL volume information in a BettingIsCool table (see 2.1) but that is Kalshi, not Polymarket.

---
## 2. Does Polymarket lag sharp bookmakers?

**Honest summary: I found no rigorous public study of Polymarket EPL prices against Pinnacle, no post that measures reaction time to confirmed line-ups, and no CLV measurement specific to Polymarket football.** What exists is below, with its limits. Do not treat the anecdotal posts as evidence of a lag.

### 2.1 Best relevant posts and sources
1. **@BettingIsCool, Pinnacle vs Kalshi/Polymarket benchmark thread, 2026-12-02 (56 likes).** https://x.com/BettingIsCool/status/2128230989344411994 . It shows a customer Q&A (images): "on the biggest US markets a blend will probably become the better benchmark... Everywhere else I expect Pinnacle to stay the reference". Data shown is from their own **Kalshi** recordings of 28/29 Nov: an EPL match traded about **776K contracts** before kickoff vs a Pinnacle EPL closing max-win limit of 30,000, close to **90% of soccer volume is in-play** (so only about 10% counts for a pre-match closing line), and Pinnacle had closing lines on 1,545 soccer matches vs Kalshi 475. **This is Kalshi, not Polymarket, and the author sells Pinnacle data.** Opinion plus own numbers, not official, no gap/latency measurement. Useful for how much pre-kickoff liquidity to expect.
2. **@OutsiderbetCom, 2026-12-05 (8 likes), Serie B only.** https://x.com/OutsiderbetCom/status/2129177486663782656 . Claims Polymarket is "very far below Pinnacle" on five Serie B matches and far thinner in liquidity (image, French). One small anecdotal sample, not EPL, no numbers in the text. Also a Pinnacle-affiliate account.
3. **@brand_mispriced X Article "Why 90% of Vibe-Coded Polymarket Bots Bleed Money", 2026-12-12 (8 likes).** https://x.com/brand_mispriced/status/2131741952013983939 (article id 2131714525258784768). Qualitative claims about football books: wide spreads (1.5c to 3.5c on thin mid-table matches, 3.4c on Sunderland v Nottingham Forest), market makers widening to 5-8c after goals, and "zero context at the T-60 lineup drop" (a model trading against a sharp line cannot know about late rotation). **No dataset, method, or sources behind the numbers (the -1.1c per share result is illustrative).** Use it as a checklist of things to measure, not as proof.
4. **@nataliexbz order-book recording, 2026-11-13 (49 likes).** https://x.com/nataliexbz/status/2121273974625587631 . NFL, not EPL, but the only post I found with recorded Polymarket sports order-book data. Result: books are wiped at the listed start; makers re-quote in 9-51 ms; most size does not return in six minutes. Relevant to anyone sampling "at kickoff".
5. **@AllBarkNoChalk, 2026-12-05.** https://x.com/AllBarkNoChalk/status/2129323245484786069 . One-off NHL comparison (Pinnacle 67% vs Polymarket US 64% on a period total). Anecdote, not soccer.
6. **@gaserdgg X Article, 2026-12-10 (6 likes).** https://x.com/gaserdgg/status/2130949959415480371 . Uses "Polymarket minute prices" over 476 NFL games for a rebalancing study. Not about lag or soccer, but shows the same minute-price source can be backtested.
7. **@pm_decoded, 2026-11-27 (3 likes).** https://x.com/pm_decoded/status/2126170431275122902 . States the claim that sportsbooks have lineup/injury/sharp-money information and Polymarket is sometimes cheaper. It is an unverified idea in a trading-strategy pitch ("Claude Code can build a small calculator"). **Ignore the trading advice.**

### 2.2 CLV measurement
- **@UnjuicedApp, 2026-11-19 (4 likes).** https://x.com/UnjuicedApp/status/2123447079502528765 . Product update: "every tracked bet now gets closing line value, even at books that never post a close, like Kalshi and Polymarket. We take the close from the sharpest book on the same line." This is the only post I found that computes CLV for Polymarket bets, and it uses another book's close (so it is a CLV against a sharp book's close, not Polymarket's own close). Vendor product post, no results shared.
- **@S_f1xed X Article, 2026-12-07 (11 likes).** https://x.com/S_f1xed/status/2129927399735173231 . A "30 rules" betting guide with a free tracker; mentions CLV tracking (compare your entry to the closing price) and has Polymarket EV examples. Generic, NBA-focused.
- **@PinacleTerminal X Article, 2026-12-07 (1 like).** https://x.com/PinacleTerminal/status/2130012274119086185 . A good explanation of raw vs no-vig CLV and what breaks when the Pinnacle close is missing (see section 3). Vendor.
- Gap: no one I found publishes a "Polymarket football CLV" series or an actual timeline of Polymarket vs Pinnacle price changes around line-up release.

### 2.3 What I'd suggest to measure yourself (read-only)
Because nothing public answers the line-up question, the tool itself is the study: record Polymarket (Data API v2 at 1-minute) and a Pinnacle-like reference (section 3) at T-3h, T-90m, T-75m, T-60m, T-30m and the last pre-start price, plus the timestamp of the confirmed line-ups (section 4). Compare with the vig removed from the bookmaker price (BettingIsCool's free de-vig calculator: https://trueodds.bettingiscool.com , OK).

---
## 3. Free or cheap sources of sharp pre-match EPL odds

**Pinnacle's own public API: closed.** Confirmed by three independent sources, none of them Pinnacle itself (pinnacle.com returned 403 to my fetch, so I could not open Pinnacle's own page):
- football-data.co.uk notes quote: "Since 23/07/2025 Pinnacle's public API for odds delivery has become unreliable meaning their odds are systematically out of date relative to odds for other bookmakers... they should be used with caution" and Pinnacle is "no longer being included for the calculation of market average and maximum odds" (quoted in @PinacleTerminal's article, 2026-12-07, https://x.com/PinacleTerminal/status/2130012274119086185 ; the page itself is https://www.football-data.co.uk/downloadm.php).
- @Arbusers, 2026-11-19: Pinnacle "closed its public API in July 2025". https://x.com/Arbusers/status/2123434241065459888 (1 like, an arbitrage-tools account).
- Pinnacle Terminal blog (vendor), updated 2026-11-30: "Pinnacle's public API has been closed to the general public since 23 July 2025": https://pinnacleterminal.io/blog/pinnacle-closing-odds (OK).
- Status: the public API is not available. Third parties resell Pinnacle prices.

**Free / cheap options, verified today:**
| Source | Free tier / cost | Terms | Pinnacle? | Link |
|---|---|---|---|---|
| **The Odds API** | Free "Starter" = **500 credits/month** (per dino.markets pricing summary, updated 2026-12-01); paid plans $30 (20K), $59 (100K), $119, $249. Cost = markets x regions per call. EPL sport key `soccer_epl`. Historical odds are paid-only (10 credits per region per market). | Official terms: storing data indefinitely, research, dashboards and model training are allowed; do not resell or redistribute the raw data as your own API/feed. https://the-odds-api.com/terms-and-conditions.html (OK) | Yes in the **eu** region, but its docs note **"Odds are from public website which may incur a delay"**. https://the-odds-api.com/sports-odds-data/bookmaker-apis.html (OK) | https://the-odds-api.com/liveapi/guides/v4/ (OK) , https://the-odds-api.com/ (OK) |
| **football-data.co.uk CSVs** | Free | Free download, with the Pinnacle warning above | **No longer reliable.** My own download of `mmz4281/2627/E0.csv` (2026/27 EPL, 140 matches to 6 Dec 2026): columns `B365*`, `Max*`, `Avg*` present, **no Pinnacle (PS/PSC) columns**. 2025/26 file `2526/E0.csv`: Pinnacle close (PSCH) filled for **210 of 380** matches. Both match @PinacleTerminal's counts (2026-12-07). | https://www.football-data.co.uk/mmz4281/2627/E0.csv , https://www.football-data.co.uk/englandm.php (OK) |
| **pinnodds.com** (third-party Pinnacle feed) | Free to view a Pinnacle soccer board; API is a paid/other plan (I did not find free-API limits) | Independent of Pinnacle ("not affiliated"); states opening/closing lines recorded from 2026-11-18 only | Pinnacle prices via their own feed | https://pinnodds.com/pinnacle-odds/soccer (OK). X post 2026-12-05 https://x.com/Pinnodds/status/2129169273092264305 |
| **PinnFeed** (vendor) | $139/month builder tier with 3 days free per a 2026-12-11 vendor post | Vendor | Pinnacle WebSocket + REST | https://x.com/PinnFeed/status/2131388742623703198 (vendor promo; plan not checked on their site) |
| **BettingIsCool "Pinnacle Data API"** | Free **de-vig calculator** only is confirmed free: https://trueodds.bettingiscool.com (OK). The API mentioned in https://x.com/BettingIsCool/status/2125557068690010391 (2026-11-25) is not confirmed free. | Vendor | Pinnacle | not verified |

Flags:
- **No genuinely free, reliable, near-kickoff Pinnacle feed exists that I could verify.** The Odds API free tier (500 credits/month) is about 166 EPL one-market, three-region calls per month, i.e. very small. For one EPL gameweek (10 matches) the free plan covers only a few snapshots. Their Pinnacle line is flagged as possibly delayed.
- Cheaper reference prices that are not Pinnacle (bet365, Betfair, market average) are in football-data.co.uk's current files (B365, Avg, Max columns) and come from the Odds API regions.
- All vendor posts here (@PinnFeed, @Pinnodds, @PinacleTerminal, @BettingIsCool, @UnjuicedApp) have something to sell. Their facts about the Pinnacle closure agree with each other and with football-data.co.uk.

---
## 4. Free EPL confirmed line-ups and injury sources

No single free official API gives confirmed line-ups programmatically. What I verified:

| Source | Content | Speed / limits | Official? | Link |
|---|---|---|---|---|
| **premierleague.com match centre / site** | Team news and confirmed starting XIs on the match page; match reports | Fetched OK (home page showed Matchweek 15 results and news). I could not confirm an official publish time for line-ups from a document; common knowledge is about 60-75 minutes before kickoff, **unverified here**. | Official | https://www.premierleague.com/ (OK) |
| **Fantasy Premier League API** (`bootstrap-static`) | Per-player `status`, `news`, `news_added`, `chance_of_playing_this_round`, `chance_of_playing_next_round`, plus gameweek deadlines and fixtures | I fetched it live: 683 players, 198 with a news line (e.g. "Hamstring injury - 75% chance of playing", with a news_added timestamp). Response header `edge-control: max-age=300` (CDN refresh about 5 minutes). **Injury/availability news only; it is not a confirmed line-up and is not documented officially.** | Unofficial (undocumented public API of the official game) | https://fantasy.premierleague.com/api/bootstrap-static/ (OK), https://fantasy.premierleague.com/api/fixtures/ (OK) |
| **API-Football (api-sports)** | Free plan: 100 requests/day, lists Line Ups, Injuries, Livescore, Fixtures, Pre-match Odds. "Free plans are limited in terms of available seasons". | Free daily quota is small. I could not confirm whether the free plan includes the current 2026/27 season. | Third party | https://www.api-football.com/pricing (WebFetch loaded it; a plain HTTP request got 403) |
| **football-data.org** | Free forever: 12 competitions, scores and fixtures **delayed**, 10 calls/minute. **Line-ups & subs only on paid plans (from EUR 29/month).** | | Third party | https://www.football-data.org/pricing (OK) |
| **Club X accounts and PL official X** | Line-ups are announced there around the same time | Not measured; no API without X access | Official club channels | not collected |

Flags: I did not find posts quantifying how fast any of these update relative to the first on-pitch announcement. Treat "line-ups about an hour before kickoff" as the commonly stated window, unverified in this research.

---
## 5. Things to ignore (trading, wallets, keys)
- The @recogard, @AKhomssi, @jasperbellx repo lists include copy-trading, market-making bots, MCP servers that can place orders (e.g. "polymarket-mcp-server"), LP reward bots, and wallet tracking. None of those are needed to read prices.
- @pm_decoded and @brand_mispriced mix research ideas with order-placement advice (limit orders, sizing, bot design). Ignore that part.
- Anything that asks for a private key, API key, wallet address, signing, or `py-clob-client` credentials. Everything in sections 1.1 to 1.3 uses only unauthenticated GETs.

## 6. Out-of-date summary
1. CLOB `/prices-history`, `/batch-prices-history` (410 since 2026-12-11). Use Data API v2.
2. Data API v1 (retired 2026-11-02).
3. Sports fee 0.03 and 25% maker rebate (changed to 0.05 and 15% on 2026-07-10).
4. Pinnacle public API and the Pinnacle columns in football-data.co.uk (not in 2026/27 files; incomplete for 2025/26).
5. Book `hash` field (empty from 2026-12-29).
6. Upcoming (not yet changed): the changelog and docs describe the NEX / Polymarket Protocol V2 rollout (new sports markets created as V2 since 2026-12-02; token field `positionIds` vs `clobTokenIds`). X posts from @VelvetSoul and @0xvacola (2026-12-12) describe a "Monday 14 Dec" engine/signing cutover. I confirmed neither on the docs pages I read, so **re-run the live endpoint checks after Monday 2026-12-14** before trusting the code paths here.

## 7. What I could not verify
- Whether the Odds API free plan gives Pinnacle EPL h2h within a useful latency; their note says it can be delayed.
- Whether API-Football's free plan includes the current season.
- Official time at which the Premier League publishes line-ups.
- Pinnacle's own statement about the API (pinnacle.com returned 403 to my fetch).
- Any public Polymarket-vs-Pinnacle EPL latency study (none found).
- The 36 GiB dataset's end date and whether it contains EPL series 10188.
- Several "free GitHub repo" lists use shortened t.co links; I resolved three (Jon-Becker, evan-kolberg, ent0n29) and did not open the others.
