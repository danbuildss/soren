# Operations runbook — schedules, alerts, backups, costs

_First written 2026-12-12 (D-015). Plain-language guide to keeping Soren's backend running._

## What runs on its own

All times are UTC. Scheduled jobs run from the `main` branch only.

**The clock is cron-job.org (D-020).** GitHub's own scheduler started almost nothing:
the first `schedule` runs came on 13 Dec around 09:00 UTC, then stopped again for hours.
So three free cron-job.org jobs press "Run workflow" through GitHub's API:

| cron-job.org job | Starts | When |
|---|---|---|
| `soren bot` | `telegram-poll` | every 10 minutes |
| `soren data` | `sync-current` | every 3 hours (Dan's job: :00 Lagos time) |
| `soren polymarket` | `polymarket-collect` | every 15 minutes (D-023; no request to Polymarket unless a match starts within 25 hours) |
| (manual) | `polymarket-history` | by hand (D-024): reads past Polymarket prices, then prints the Polymarket vs bookmakers report; rerun to continue |
| `soren backup` | `backup` | Sundays 03:23 (Lagos time in cron-job.org; the hour does not matter) |

- They use one fine-grained GitHub token: this repository only, "Actions: read and
  write". **It expires on 2027-03-13.** Before then, make a new one (same settings) and
  paste it into each job's `Authorization` header (`Bearer github_pat_…`).
- If it leaks: GitHub → Settings → Developer settings → Personal access tokens → delete it.
- A test run in cron-job.org should show **204**; 401/403 means the token is wrong or
  expired.
- The GitHub crons stay as a second clock. Concurrency groups stop duplicates.

| Workflow | When | What it does |
|---|---|---|
| `sync-current` | Every 3 hours, at :17 (D-018) | Downloads this season (FPL) → confirms results (football-data.co.uk) → scores finished matches → forecasts the next 7 days → writes the reports → Telegram briefing (once a day) → **health check** |
| `telegram-poll` | Every 10 minutes | Answers Telegram messages from allowed users (`docs/TELEGRAM.md`); does nothing until the bot token secret exists |
| `ingest-history` | Mondays 05:41 | Re-checks past seasons (OpenFootball) |
| `backup` | Sundays 03:23 | Saves every table; keeps the copy for 90 days; runs the health check |
| `ci` | Every code change | Lint + all tests |
| `backtest`, `providers-check`, `db-migrate` | Manual only | Evaluation, provider access checks, database changes |

## The health check (`soren health`)

The run turns red when any of these is true:
- the current-season download is more than 36 hours old;
- a match kicked off more than 6 hours ago and still has no result;
- a daily job (download, scoring, forecasting) has not succeeded for 36 hours, or its last
  run failed;
- a match in the next 48 hours is missing a forecast from any model;
- a finished match with forecasts has gone more than 12 hours without being scored;
- two sources give different final scores for the same match this season;
- the Telegram bot, once it has run, has not polled successfully for 3 hours.

Abstentions are listed but don't turn the run red, because a model may rightly abstain.

## Alerts

When a scheduled job fails, GitHub opens an issue titled **"Soren alert: <workflow>
failed"**. The issue mentions the repository owner, so GitHub sends an email. Repeated
failures add comments to the same issue. When the job next succeeds, the issue gets a
"Recovered" comment and closes itself.

**What to do with an alert:** open the run log from the issue's link and tell Claude.
Most failures fix themselves on the next run, for example when a provider is briefly
down. Data is never changed by a failed run.

**One gap that can't be fixed from inside GitHub:** if GitHub stops starting scheduled
jobs at all, nothing runs, so nothing can raise an alarm. The weekly `backup` job also
runs the health check, so a stopped schedule is caught within a week. On top of that,
whoever is on duty looks at the Actions tab now and then.

## Backups

- Weekly, as a GitHub artifact called `soren-backup-<number>`, kept for 90 days.
  Download it from the backup run's page.
- It contains one gzipped CSV per table plus `manifest.json`, which lists row counts and
  SHA-256 checksums.
- Check a copy: `soren backup verify <folder>`.
- **Emergency restore** (admin only, into a new empty Supabase database):
  1. `soren db migrate --database-url <ADMIN_URL>`
  2. `soren backup restore <folder> --database-url <ADMIN_URL>`

  The restore refuses a database that isn't empty. It brings back every row with its
  original id, including every ledger entry. Tested in `tests/test_db_backup.py`.

## Supabase free plan: pausing

Supabase pauses a free project after about a week of too little *database activity*
([Supabase docs](https://supabase.com/docs/guides/platform/free-project-pausing); a
Supabase staff answer says small writes count —
[discussion](https://github.com/orgs/supabase/discussions/33121)). Soren writes to the
database twice a day: snapshots, observations and job records. If Soren ever is paused,
Supabase emails first, and the project can be resumed from the dashboard (**Resume
project**) for up to a year.

## Costs (free, except the capped AI chat)

- **GitHub Actions:** the repository is public (checked 2026-12-12), and standard
  GitHub-hosted runners are free for public repositories. If it is ever made private,
  the Telegram poll alone (about 3 minutes, 144 times a day) would use far more than the
  free monthly allowance; check Settings → Billing first.
- **Supabase:** free plan.
- **Data:** OpenFootball (public domain), FPL feed (free, no key), football-data.co.uk
  (free).
- **AI chat (D-019, the one paid exception to D-010):** Bankr's AI service, capped at an
  estimated **$5 per UTC day**. Each call's estimated cost is in `soren.ai_usage`.

## Known seasonal event

Around July, the FPL feed switches to the new season. Until the new fixtures appear,
`sync-current` stops with a clear "season rollover" error and an alert is raised. That is
expected; it needs a short check before the new season starts.
