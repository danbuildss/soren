# Open-source reference projects

_Studied 2026-12-12. Each repository was cloned at its latest commit on that date
(shallow clone) and read: source, tests, workflows and data files, not only the README._

**Labels**
- **[V]** Verified by reading the code or data files.
- **[C]** The project's own claim, not checked by us.
- **[A]** Our assumption or inference.

**Limits on what we could check**
- We read latest commits only, without git history.
- GitHub issues and releases could not be read from this environment: the API is
  scoped to Soren's own repository.
- `codebyollie/forecast-agents` could not be cloned: it is private or does not exist.

---

## 1. The Open Model — `Hicruben/theopenmodel` (commit `ee4a1dd`, 2026-12-11)

**What it does [V]**
- Daily forecasts for the top five European leagues: 1X2 probabilities, exact-score grid,
  BTTS and over/under.
- Season odds (title, top 4, relegation).
- A public track record.
- A static Next.js website.

**Architecture [V]**
- Next.js 15 static export, deployed to Cloudflare Workers.
- One GitHub Action (`daily.yml`, 03:30 UTC) runs the whole pipeline: fetch data, run
  the model, write the snapshot, commit it back to the repo, deploy, check the site, and
  post to Telegram behind a switch.
- No database: state is JSON and CSV committed to git (`data/`).
- No automated tests [V]. `AGENTS.md` says: "There is currently no automated test
  framework".

**Data sources [V]**
- ClubElo CSV for ratings (`scripts/fetch-clubelo.mjs`).
- API-Football for fixtures, squads and injuries. Its workflow notes it is on the free
  plan, with steps marked `continue-on-error`.
- A free results fetcher (`fetch-results-free.mjs`).
- News headlines, linked to their sources rather than copied.

**Mathematics [V]** (`lib/model.ts`)
- Expected goals: `λ = clamp(1.35 + (Elo_home + 65 − Elo_away)/400, 0.3, 3.5)`.
- Away goals `μ` use `−65/2` as the home bonus.
- Dixon–Coles τ correction with fixed **ρ = −0.13** over a 0–8 goals grid.
- The constants are **not fitted per league**. They were carried over from the World Cup
  model. The club backtest says a 750-point sweep found no gain.
- Season odds (`lib/season.ts`): 5,000 seeded Monte Carlo runs of a **full** double
  round-robin from current Elo.
  - **Verified weakness:** `simulateSeason` takes only the club list. Points already won
    this season are ignored, so in December it still simulates a whole new season.

**Validation [V]**
- `data/club-backtest.json` (generated 2026-08-17) is a walk-forward backtest that reads
  ClubElo as it stood the day before each match. It covers 3 seasons (2023–2025) and 3,362
  matches.
  - Brier 0.6006, log loss 1.0048, ECE 0.68%, accuracy 51.0%.
  - Market benchmark (football-data.co.uk closing odds, margin removed, 5,256 matches):
    Brier 0.5743, log loss 0.966.
  - The backtest excludes clubs outside the current rosters, which is a selection bias.
    The file itself admits this.
- Season-projection calibration has its own backtest (`scripts/backtest-season.ts`).
- Experiments are documented with "shipped: false" verdicts:
  - Injury adjustment: rejected as possibly hindsight.
  - xG blend: rejected because calibration got worse.
  - Own Elo: kept only as a stall fallback (`lib/elo-live.ts`).

**Forecast ledger [V]**
- `scripts/snapshot.ts` writes `data/snapshots/YYYY-MM-DD.json` once a day, never
  overwriting it. It locks matches that kick off within 8 days.
- `lib/record.ts` scores each match using the **latest snapshot generated strictly before
  kickoff**.
- The git commit time is the proof of timing. That is weaker than a database clock: a
  snapshot could be generated locally and committed later, and git dates can be set by
  the author [A].
- 83 snapshot files are present.

**Uncertainty and missing data [V]**
- Lambdas are clamped to 0.3–3.5.
- `check-data-freshness.mjs` detects ratings that look fresh but have stopped moving.
- When ClubElo stalls, `elo-live.ts` applies its own K=20 updates only to results ClubElo
  has not yet priced in.
- No abstention: every fixture gets a number [V].

**Memory and autonomy [V]**
- One daily cron. No agent and no LLM in the code. No LLM SDK is in `package.json`.
- `data/briefs.json` (editorial "model briefs") is read by `lib/briefs.ts`. We did not
  find the code that writes it [V], so it is made outside the repository [A].

**Implemented vs advertised**
- The README says the World Cup model was "independently ranked #1 … by both Claude and
  ChatGPT". This is a marketing claim, and an LLM ranking is not a measurement.
- The "61.9%" figure comes from the World Cup model, not the club model. The club model
  reaches 51.0%. The repository's own `backtest-club.mjs` header says this plainly.

**Reuse:** code is MIT and data is CC BY 4.0 (see `LICENSE_REVIEW.md`).

**What Soren should do differently**
- Fit the model on EPL data. Soren's Elo and Dixon–Coles already are fitted.
- Keep a database-enforced ledger and abstentions.
- Season simulation must **start from the current table** and simulate only the
  remaining fixtures.
- Copy:
  - the published "experiments not shipped" log;
  - the freshness check for providers whose ratings stop moving;
  - the Telegram on/off switch.

## 2. World Cup model — `Hicruben/world-cup-2026-prediction-model` (2026-07-19, MIT)

**Architecture and mathematics [V]**
- About 320 lines of Node (`elo.mjs`, `backtest.mjs`, `calibrate.mjs`, `predict.mjs`,
  `track-record.mjs`).
- Elo with a competition-weighted K (friendly 18 … World Cup 55) and a goal-margin
  multiplier `(11+d)/8`.
- Expected goals and Dixon–Coles as in the club model (ρ = −0.13, home advantage 75).

**Validation [V]**
- `backtest.mjs` runs walk-forward over `data/results.json`: 913 matches,
  **2023-11-16 → 2026-06-11**, with a 150-match burn-in. It computes RPS, Brier, log loss
  and a 10-bin ECE.
- **Leakage risk [V/A]:** the ratings start from a hand-set `SEED` table described as
  "long-run strength priors for the 48 finalists". The 48 finalists were only known at
  the end of the period being tested. If these priors were set with 2026 knowledge [A],
  the backtest starts with future information, which would flatter its 61.9% accuracy.

**Lesson for Soren:** Soren's Elo starts every team at 1500 (`soren/models/elo.py`). Data starts in
2010-11, but scored seasons start in 2014-15 (`reports/evaluation_en.1.md`), so ratings
warm up on real results, never on hand-set priors [V]. Keep it that way.

## 3. Penaltyblog — `martineastwood/penaltyblog` (v1.13.2, 2026-11-23, MIT)

Soren already depends on it (Dixon–Coles, `pip install penaltyblog`).

**What it does [V]**
- Python library with Cython hot paths.
- Goal models: Poisson, Dixon–Coles, bivariate Poisson, negative binomial,
  zero-inflated Poisson, Weibull copula, and Bayesian / hierarchical Bayesian goal models.
- Ratings: Elo, Massey, Colley, pi-rating.
- Metrics: RPS, Brier, ignorance score.
- Time-decay weights (`dixon_coles_weights`, default ξ = 0.0018).
- `implied`: margin removal by 7 methods (multiplicative, additive, power, Shin,
  differential margin weighting, odds ratio, logarithmic).
- Also included: a `betting` module (Kelly, arbitrage), a `backtest` module that runs a
  virtual betting account, scrapers (ClubElo, FBref, Understat, football-data.co.uk),
  an FPL helper, a data pipeline (`matchflow`), xT and visualisation.

**Validation**
- 61 test files [V].
- It is a library, so it publishes no forecasts and has no track record.

**Agent documentation**
- The docs (`docs/agent/index.rst`) point coding agents to
  `.claude/skills/penaltyblog/SKILL.md`. **That file is not in the `master` branch as of
  2026-11-23 [V]**, so this is advertised but not present.
- `context7.json` registers the repository with Context7.

**Uncertainty:** the model classes give point probabilities. The Bayesian classes give
posterior samples [V by class names; posterior API not exercised].

**What Soren should do**
- Keep using it for goal models.
- Use `implied` (Shin or power method) for D-016 margin removal instead of writing our own.
- Add the **pi-rating** and **bivariate Poisson** as candidate challengers. Test them
  through our backtest before any deployment.
- **Never** use `betting` or `backtest.Account`: they are wagering tools, outside Soren's
  scope.

## 4. Football Predictor — `Samatuly/football-predictor` (v0.1.0, 2026-11-15, MIT)

**What it does [V]**
- A Claude Code plugin made of skills (`predict`, `backtest`, `odds`, `ratings`,
  `track`, `tournament`, `data`), two agents (`context-scout`, `model-reviewer`) and a
  NumPy core.
- Covers international matches only (results data: martj42/international_results, CC0).

**Mathematics [V]**
- Dixon–Coles with a time-decay half-life of 1,460 days (the default).
- Elo→Poisson as the fallback.
- Totals calibration.

**Leakage prevention [V]**
- `dc.fit(matches, as_of)` fits strictly on matches before `as_of`.
- The output carries `last_match_in_data` and `days_stale`.
- `core/tests/test_backtest.py::TestNoLeakage` checks two things:
  - a pre-match rating does not change when that match's result or later results change;
  - the backtest forecast for a match is identical when its result is flipped.
- `test_dixon_coles.py::test_no_future_leak`.

**Ledger [V]:** an append-only JSONL with `logged_at`. Append-only is enforced by
convention only, not by the system.

**Agent rules [V]** (`skills/_shared/accuracy-rules.md`)
- Probabilities come only from the core.
- The scout "does not state probabilities".
- Join data by ID, not by name.
- Every report has Sources, Assumptions and Limitations sections.
- "A gap from the market is not a value bet until the model has beaten the market in a
  backtest."

**Results [C]:** RPS 0.1711 on 15,685 internationals. It says plainly that the market
beat it on one live round.

**Soren already has this [V]:**
`tests/test_models.py::test_changing_future_results_does_not_change_earlier_forecasts`
tampers with later results and checks that earlier forecasts are unchanged, and that the
tampering does affect later forecasts. Worth copying from this project: `days_stale` on
every forecast output, and Sources / Assumptions / Limitations sections in reports.

## 5. MiroShark — `MiroShark/MiroShark` (2026-12-09, AGPL-3.0)

**What it does [V]**
- An LLM multi-agent *social simulation*:
  - a document becomes a Neo4j knowledge graph;
  - graph-grounded personas are created (with optional Nemotron demographic anchors);
  - the personas post, argue and trade on simulated Twitter, Reddit and a Polymarket-style
    market (an LLM-generated market);
  - a ReACT report agent writes up what happened.
- Flask backend, Vue frontend, an MCP server with graph and report tools
  (`list_graphs`, `search_graph`, `get_reasoning_trace`, …), and 84 test files.

**Validation [V]**
- The "Predictive Accuracy Ledger" is a **manual annotation**: "Called it / Partial /
  Called wrong" plus a URL.
- There is also a binary resolve endpoint.
- It uses no proper scoring rule such as Brier, RPS or log loss.

**Cost [C]:** about $1 per simulation with paid LLM keys. Aeon has a
`miroshark-matchday` skill that pays $1 USDC per simulation over x402 [V].

**Verdict**
- The probabilities and "beliefs" are LLM-generated. That breaks Soren's rule that the
  LLM never produces probabilities.
- AGPL-3.0 means copying code would bind Soren to AGPL, including for network use.
- **Use ideas only:** a graph of entities for research memory, and separate,
  independent perspectives (Scout vs Skeptic).

## 6. Additional source code (Tier 3)

| Repo | Licence | What it actually is [V] | Take for Soren |
|---|---|---|---|
| `yukunai/football-predictor` (2026-05-31) | **No licence file** → all rights reserved | Dixon–Coles with an Elo prior, FastAPI and an Alpine UI. `models/champion_challenger.py`, `calibration.py`, `repair_policy.py`. The README describes a "safety shrinkage layer" towards less confident probabilities for thin, stale or uncalibrated data | Ideas only: champion/challenger promotion, and shrinking when data is weak. **No code reuse.** |
| `SumukhaK/football-intelligence-platform` (2026-12-06) | MIT | XGBoost "Drishti" with SHAP, Dixon–Coles goals and a local Ollama assistant. `ai/evaluation/assistant_grounding.py` checks that **every number in the assistant's answer appears in the API's prediction or explanation responses**, and asks about a fake team | Copy the **number-grounding check** for any LLM text Soren sends |
| `serayd61/football-predictions-open-data` (2026-12-11) | CC BY 4.0 (data) | CSVs of pre-match probabilities from footballanalytics.pro, "nothing filtered by outcome". Live from 2026-06-07 to 2026-12-11: 1,941 matches, Brier 0.5974. **Premier League: 124 matches, Brier 0.6353, hit rate 43.5%** [C, from its README] | A public live record from a third party. It shows that live results are often worse than backtests |
| `openfootball/awesome-football` (2026-12-10) | (list) | A curated list of about 55 football data links | Index for finding sources; nothing to run |
| `probberechts/soccerdata` (2026-10-18) | Apache-2.0 | Scrapers/readers for ClubElo (`http://api.clubelo.com`, plain HTTP), ESPN, FBref, Sofascore, SoFIFA, Understat, WhoScored and match history, with local caching | Possible ClubElo reader. Scraping sites like FBref and WhoScored conflicts with their terms, so avoid. Issue #977 (ClubElo access) **could not be read** from here |
| `codebyollie/forecast-agents` | — | Not reachable (private or missing) | — |
