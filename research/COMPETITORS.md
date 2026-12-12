# Competitive intelligence

_As of 2026-12-12._

**How we could look at these sites.** This build environment's network blocks
theopenmodel.com, quotient.social, sharppunter.com, clubelo.com, theanalyst.com,
footlab.ai, forecastfc.com and kickoffhour.com. Where a product has public code, we read
the code (see `OPEN_SOURCE.md`). Otherwise we used **web-search summaries only**. Those
summaries are the companies' own descriptions or third-party write-ups: **[C]** claims,
not verified facts. **We have no knowledge of any private implementation, and none is
assumed.**

| Product | What it is | Engine | LLM role | Validation published? | Wagering link | Evidence level |
|---|---|---|---|---|---|---|
| **The Open Model** | Free, open site: top-5 leagues | ClubElo → Dixon–Coles (fixed constants) → Monte Carlo | None in code | Yes: daily git snapshots and a scored ledger (Brier, ECE) | "Not betting advice" | **Code read [V]** |
| **Quotient** | Paid ($49.99–149/month) AI forecaster "Q" on prediction-market questions | LLM agents read news and output a probability; compared with market prices as "Signals" | **LLM makes the number** | Says every Signal is scored after resolution, misses included, at app.quotient.social/performance | "Mandate Markets" turn forecasts into positions on the user's Polymarket or Hyperliquid account | Search summaries [C] |
| **SharpPunter** | Has an X account and a Telegram bot | Unknown | Unknown | Unknown | Unknown | **Nothing found**: searches returned no page about it |
| **ClubElo** | Free Elo ratings for European clubs, CSV API | Elo. Secondary sources say K = 20 and an EPL home advantage of about 53 points [unverified] | None | Ratings only, no probability record | No | Search; used by The Open Model and soccerdata [V that they call it] |
| **Opta Analyst** | Media "supercomputer" forecasts | Match probabilities from **betting-market odds + Opta Power Rankings**, then thousands of season simulations; weights not public | Not stated | Season reviews (e.g. 2023-24) [C] | Uses odds as an input | Search [C] |
| **Footlab AI** | Statistics site with an API | Own statistical model. Uses official xG where a provider has it and estimates it from shots on target elsewhere. **API-Football published 1X2 odds feed the calculation**, but are not shown | Not stated | Says accuracy is "tracked publicly" | Says it is "not a betting site" | Its data-sources page, via search [C]. Methodology and API pages not reached |
| **ForecastFC** | — | — | — | — | — | **Nothing found** |
| **KickoffHour** | Has methodology and AI-policy pages | — | — | — | — | **Nothing found**. Search returned a different site (Kickoff.ai) |
| **footballanalytics.pro** (found via Tier 3) | Prediction site with an open CSV ledger | Not studied | — | Yes: 1,941 live matches; EPL Brier 0.6353 over 124 matches [C, from its data repo] | — | Data repository read [V] |

## Patterns across the field
1. **Whoever publishes honest numbers loses to the market.**
   - The Open Model: Brier 0.6006, against 0.5743 for the market [V, its file].
   - Samatuly's model was beaten by the market on its first live round [C].
   - Opta and Footlab feed betting odds into their models [C].
   - Soren should **measure** itself against the market (D-016) and must not secretly
     copy it.
2. **"Public record including misses" is the standard trust signal.** It is used by The
   Open Model, Quotient [C] and footballanalytics.pro. Soren's record is stronger, since
   the database clock and triggers enforce it, but it is **private**. Making a
   tamper-evident copy public is optional and Dan's call.
3. **LLM-made probabilities (Quotient, MiroShark) are a different product.** They are
   not reproducible, are hard to calibrate, and cost money per run. Soren's position
   remains: statistics make the numbers; the LLM gathers evidence and explains.
4. **Accuracy claims are often mixed up.** The Open Model's "61.9%" is the World Cup
   model, while its club model reaches 51.0% [V]. Soren reports only proper scores (RPS,
   Brier, log loss, ECE) with sample sizes and dates.

## Where Soren is different (and should stay)
- Statistics fitted on the EPL, with a walk-forward backtest:
  - Dixon–Coles: RPS 0.2004, Brier 0.5801 on 4,575 matches (as of 2026-12-12 15:05 UTC).
  - Not directly comparable with the numbers above: different leagues and seasons.
- A database-enforced, append-only ledger. Forecasts are rejected at or after kickoff.
- **Abstention** when data is stale or thin. No competitor we saw abstains.
- No wagering, no "picks", no odds shown before kickoff.
