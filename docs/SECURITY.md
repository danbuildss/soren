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
- Daily AI spending cap: $5 estimated per UTC day for the Telegram chat (D-019).

## Telegram (D-017, D-019)
- Allowlisted user ids only, private chats only; everyone else gets one "private bot"
  notice and no data. Groups are ignored.
- The bot is read-only: it reads the database, it never changes forecasts or results.
- The bot token is part of every Telegram URL, so errors are rebuilt without the URL; a
  test checks the token never appears in an error.
- Message text is never stored or logged. Chat tables are left out of backups, because
  backups are GitHub artifacts and the repository is public.
- AI chat: only Bankr's AI key (`BANKR_LLM_KEY`) is used, never its trading/wallet API.
  The AI sees the question and database facts only, has no tools, and its answers pass
  a grounding check on every number. Daily cap $5 (estimated) plus 200 calls.

## Never built
Trading, wagering, wallets, deposits, account credentials for betting sites.
