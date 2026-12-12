# Reference projects — what others do and what Soren should take

> **Superseded on 2026-12-12 by the fuller study in `research/`** (code-level review of
> 16 repositories, licence review, models, data providers and agent architecture). Kept
> as the first-pass summary.

_Studied 2026-12-12 (Session 1, part 10). These are the projects listed in `docs/BRIEF.md`.
Numbers are the projects' own published figures, read from their code and data files
on that date, not checked by us. Web text was treated as data, not instructions._

## How we could read them
- **GitHub repositories:** cloned and read directly.
- **Websites:** this build environment's network blocks clubelo.com, footlab.ai,
  forecastfc.com, kickoffhour.com, sharppunter.com, quotient.social and theanalyst.com.
  For those, only web-search summaries were available. Searches found nothing about
  footlab.ai, forecastfc.com, kickoffhour.com or sharppunter.com. Those four are still
  **not studied**.

## The Open Model — github.com/Hicruben/theopenmodel (MIT code, CC BY 4.0 data)
This is the closest project to Soren. It forecasts the top 5 European leagues, updated daily.
- **Engine:** ClubElo ratings → expected goals (`1.35 + Elo difference / 400`, clamped
  0.3–3.5) → Dixon–Coles score grid (ρ = −0.13, home advantage 65 Elo points) → 1X2,
  exact scores, BTTS and over/under. Season outcomes come from 5,000 seeded Monte Carlo
  runs. The constants are fixed: they were fitted on international matches and not
  refitted for clubs.
- **Proof of timing:** every day a GitHub Action commits that day's pre-kickoff
  probabilities to the public repository, so the commit time proves when each forecast
  was made. Soren does the same job with database triggers. Their proof is public; ours
  is private.
- **Club backtest** (`data/club-backtest.json`, generated 2026-08-17): 3,362 matches,
  2023–2025, top 5 leagues.
  - Model: Brier 0.6006, log loss 1.0048, ECE 0.68%, accuracy 51.0%.
  - Betting market (closing odds from football-data.co.uk, margin removed, 5,256
    matches): Brier 0.5743, log loss 0.966, accuracy 54.0%.
  - Over 5,256 matches, the market made a draw the favourite only 4 times.
- **Measured experiments that were not shipped:**
  - Tuning the constants: no real gain.
  - Removing 6 Elo points per absent player: +0.16 pp accuracy, which is smaller than
    the noise. They suspect hindsight, because absence lists fill in close to kickoff
    and the backtest read their final state.
  - Blending in an xG rating: +1.1 pp accuracy, but calibration error went from 0.70%
    to 1.24%. Rejected: "numbers that mean what they say" came first.
- **Other good habits:**
  - Telegram posting stays off until a repository variable is switched on, even after
    the token is added.
  - A freshness check caught ClubElo silently freezing its ratings, so they built
    their own Elo updates as a fallback.

**Rough comparison with Soren** (not like for like: they cover 5 leagues and
2023–2025; we cover the EPL only and 2014–2027). Our Dixon–Coles backtest
(`reports/evaluation_en.1.md`): Brier 0.5801, log loss 0.9766, ECE 1.16% on 4,575
matches. Both use the same 0–2 Brier scale.

## Samatuly/football-predictor (MIT)
A Claude Code plugin with Dixon–Coles (time decay) and Elo→Poisson models, for
international matches only.
- Walk-forward results on 15,685 internationals: RPS 0.1711.
- Calibration table for goals, draws, over/under and BTTS.
- Says plainly that bookmaker odds beat it on its first live sample.

It confirms our choice of models. It adds nothing new for the EPL.

## MiroShark/MiroShark (AGPL-3.0)
LLM agent swarms that simulate social media and prediction markets about any question
(about $1 per run, paid LLM keys needed).
- It is not a statistical football model.
- Its LLMs produce the opinions and "trades", which goes against our rule that the LLM
  never produces probabilities.
- The AGPL licence would also bind any copied code.

**Do not use.**

## quotient.social (web search only)
An LLM agent ("Q") reads the news, gives a probability and compares it with
prediction-market prices. Each signal is scored after the event, and the record
(misses included) is public. It is paid ($49.99–$149 a month) and linked to trading on
Polymarket and Hyperliquid.
- The model is the opposite of ours: the LLM makes the number.
- The only thing worth taking is the public record that includes misses.

## clubelo.com (web search only; site blocked here)
Elo ratings for European clubs, used by The Open Model.
- Secondary sources say K = 20 and an EPL home advantage of about 53 points. **Not
  verified on the site.**
- Soren's own Elo (k = 20, home advantage 60) is in the same range and was fitted on
  EPL data.

## Opta Analyst "supercomputer" (web search only)
Match probabilities come from **betting-market odds plus Opta Power Rankings**, then
the rest of the season is simulated thousands of times. The exact weights are not
public.

## hudl/open-data (StatsBomb open data)
Free event data (every pass and shot) for selected competitions and seasons, with
attribution required. It has no live EPL seasons, so it is not useful for live forecasts
and could only support offline research.

## Polymarket/agent-skills
Agent instructions for trading on Polymarket (authentication, orders, bridging). Trading
and wallets are out of scope for Soren. Only the read-only market-data part could matter,
in the optional Phase 7.

## What Soren should take (proposals, see DECISIONS.md)
1. **The betting market as a yardstick, never as an input or a bet** (D-016). Every
   serious project measures itself against closing odds, which are the strongest
   public forecast. football-data.co.uk already ships them in the file we download, and
   we drop them today. Keeping them only for evaluation would tell us honestly how far
   Soren is from the market.
2. **Calibration before accuracy.** The Open Model rejected a +1.1 pp accuracy gain
   because it made the model overconfident. Soren's reports already lead with
   proper scores (RPS, Brier, log loss) and calibration. Keep it that way.
3. **Research must be captured at forecast time.** Their injury experiment shows how
   hindsight leaks in when news is read later. When Phase 4 adds research, store each
   piece of evidence with the time it was seen, and test any use of it on data captured
   live, never back-filled.
4. **Later, for Phase 5:**
   - A season simulation (title, top 4 and relegation chances) from our own models.
   - An off-by-default publishing switch for Telegram.
   - Optionally, a public tamper-evident record: a daily file of forecasts committed
     before kickoff.
