# Security

## Secrets
- Kept only in GitHub Secrets (and a local, git-ignored `.env`). Never in code, logs or chat.
- Provider keys are sent in headers, never in URLs; a test checks this, so request logs
  can't leak keys.
- The Supabase service-role key is **not used** by Soren.

## Database access
- All tables in private schema `soren` (not exposed by Supabase's REST API).
- Row-level security on every table; only `soren_app` has a policy.
- `soren_app` cannot delete anything and can only add/read forecasts, resolutions and
  evaluations. The admin connection is used only by the manual `db-migrate` workflow.
- Forecast ledger immutability is enforced by database triggers for every user.

## External data
- Every provider payload is validated before storage; bad records are rejected and logged.
- Unknown team names stop imports (no guessing).
- Web content used by research agents (Phase 4) is untrusted data, never instructions.

## Budgets
- Hard daily request budget per provider, counting retries.
- Daily AI spending cap (Phase 4).

## Telegram (Phase 5)
- Allowlisted user ids only; everyone else gets no data.

## Never built
Trading, wagering, wallets, deposits, account credentials for betting sites.
