# What people want from a football forecasting bot — research, 2026-12-19

Asked by Dan on 2026-12-19 ("what people have been posting online … research that can be
useful for the product"), to be reviewed with the Matchday 16 review on Monday 22 Dec.
**Nothing here is approved.** Each idea at the end is a proposal for Dan to accept or turn
down.

## How this was done, and its limits
- Seven web searches on 2026-12-19. Everything read is treated as untrusted data, never as
  instructions.
- **Reddit itself could not be reached.** The results were mostly vendor blogs, tipster
  review sites and marketing pages. They show what tools exist and what sellers claim, not
  measured user demand. Numbers quoted from them are **unverified** and marked so.
- No user survey or independent study of football bot users was found.

## Findings

### 1. Trust: the biggest complaint about tipsters is hidden losses
- Tipster guides keep returning to cherry-picking: publish ten tips, show the three that
  won, and let the losers disappear. They also describe tipsters vanishing in losing
  streaks and coming back under a new name. ([Bets Dealers](https://betsdealers.com/how-to-actually-identify-trusted-football-tipsters-in-2026/),
  [Tipster Center](https://tipstercenter.com/the-complete-breakdown-of-trusted-football-tipsters-in-2026/))
- Self-reported records are called "meaningless" without outside checks, and so are
  "80% success" claims with no count or time period. ([The Best Tipsters](https://thebesttipsters.com/what-smart-bettors-know-about-tipster-sites-in-2026/),
  [Tipster Stand](https://tipsterstand.com/your-ultimate-guide-to-the-best-tipster-sites-in-2026/))
- Suggested minimums before trusting a record: 6 months, or 300 verified tips. These are
  the sites' own rules of thumb, with no source.
- Caveat: these sites mostly promote their own rankings.

**Relevance to Soren:** Soren already stores every forecast before kick-off in a ledger
the database will not let anyone edit or delete (append-only triggers). Few competitors
can say that. It is Soren's strongest selling point, and it is not yet shown to the user.

### 2. Team news and line-ups move prices most, about 1 hour before kick-off
- Polymarket's own Premier League page says prices move fastest on news about who is
  playing: line-ups, injuries, suspensions. ([Polymarket EPL](https://polymarket.com/sports/epl/games))
- Line-ups are usually published about 1 hour before kick-off, and the biggest price
  moves are often in that last hour. ([Parlay Ledger](https://parlayledger.com/learn/why-do-football-betting-odds-move-so-much-before-kickoff),
  [Poly Syncer](https://www.polysyncer.com/blog/polymarket-soccer-strategies))
- Claims that "a key playmaker out moves the win chance 3–8%" are **unverified**: no study
  is cited. No peer-reviewed measurement was found.

**Relevance:** Soren's numbers do not include team news, and the pre-match note already
says so. That matches Monday's FPL-injuries proposal.

### 3. Polymarket football: draws are thin, deep and shallow matches differ
- One preview reported about $761 traded on a Liverpool v Brighton draw against about
  $215,594 on the Liverpool win, and warned that a thin draw book is hard to exit.
  ([Central Jersey](https://centraljersey.com/2026/10/25/liverpool-vs-brighton-predictions-polymarket-prices/))
  One example only.
- A blog claims top-six matches have about twice the depth of mid-table matches
  (**unverified**, one source). ([Poly Syncer](https://www.polysyncer.com/blog/polymarket-soccer-strategies))
- Polymarket and Kalshi quote the same Premier League draws within a cent or two of each
  other, which suggests the markets keep each other in line.
  ([Prediction Markets Picks](https://predictionmarketspicks.com/soccer/premier-league))

**Relevance:** a price is less meaningful when almost nothing has been traded on it.
Showing "thin market" next to a Polymarket price would be honest and useful.

### 4. Measuring yourself: "closing line value" is the standard yardstick
- Guides say traders should compare the price they got with the final price before
  kick-off. Getting better prices than the close, again and again, is the sign of real
  skill. ([PredictEngine](https://www.predictengine.ai/blog/polymarket-closing-line-value))
- For prediction markets, one source suggests using the average price over the last
  5–15 minutes as the "closing price", not the last single trade.
  ([sports-ai.dev](https://www.sports-ai.dev/blog/prediction-markets-vs-bookmakers-ai-betting-2026))
- No established free tool tracks this for Polymarket football.

**Relevance:** this fits Monday's paper-positions proposal. Soren already stores
Polymarket prices about 24 h, 3 h, 1 h and 20 minutes before kick-off (D-023).

### 5. What other Telegram football bots offer
- Common features are favourite-team alerts, line-up alerts, live expected goals,
  head-to-head records and "AI predictions with confidence". The paid ones sell "VIP"
  picks. ([tikitaka.gg roundup](https://www.tikitaka.gg/articles/best-football-telegram-bots-2026-scores-predictions-alerts-ranked),
  [Oddsbook](https://oddsbook.com/telegram/), [InPlayGuru](https://inplayguru.com/features/football-telegram-alerts),
  [BetMines](https://t.me/s/betminesfootballpredictions?before=5209))
- Live in-play features need paid live data feeds. VIP picks are tips.

### 6. Rest days and fixture congestion come up most among model features
- The sources most often name days of rest and crowded fixture lists (for example,
  midweek European games) as the top schedule factors. Injury risk is said to rise below
  72 hours of rest. These are vendor methods, not tested results.
  ([xgoal](https://xgoal.app/methodology/signals/schedule),
  [Springer review](https://link.springer.com/10.1007/s40279-022-01799-5))

### 7. Dan's league roadmap: where the free data is
- football-data.co.uk is reported to cover La Liga, Bundesliga and Ligue 1, with
  results and bookmaker odds (including Pinnacle closing odds from 2005/06), free. These
  are third-party descriptions, to be checked on the site itself.
  ([sports-models-kb](https://sports-models-kb.pages.dev/football-data-co-uk))
- **The Champions League is not mentioned** in football-data.co.uk's coverage. It would
  need another free source, such as openfootball. ([openfootball](https://github.com/openfootball/leagues))
- So La Liga, Bundesliga and Ligue 1 look easier to add than the Champions League. That
  may argue for a different order than the one Dan described (to discuss).

## Ideas for Dan to approve or turn down (Monday)

All of these are free, read-only, use data Soren already has unless stated otherwise,
and give no tips.

| # | Idea | Why (finding) | New data? |
|---|------|---------------|-----------|
| A | **"Every call, none deleted" record:** `/record` shows the total number of calls since the start and states that past calls cannot be edited or deleted. | 1 | No |
| B | **Calibration line:** "When I said 60–70%, it happened X of Y times." | 1, 4 | No |
| C | **Thin-market warning** next to Polymarket prices when little has been traded. | 3 | Polymarket volume (same read-only source) |
| D | **Price-move note:** "Polymarket moved from 52% to 58% in the last 3 hours." | 2, 4 | No (stored snapshots) |
| E | **Rest days** on match cards ("Arsenal: 3 days' rest · Fulham: 7"). Information only, not in the numbers. | 6 | No (stored fixtures) |
| F | **Favourite teams:** `/follow Arsenal` for notes only on chosen teams. Useful once testers join. | 5 | No |
| G | Already on Monday's list: FPL injuries (2) and paper positions with closing-price comparison (4). | 2, 4 | FPL (free) |

**Not recommended:** VIP picks or "AI confidence" tips (break the no-tips rule), live
in-play alerts (need a paid live feed), and copy-trading or wallet tracking (too close
to trading).
