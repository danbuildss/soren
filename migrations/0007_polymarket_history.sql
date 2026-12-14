-- Soren 0007: Polymarket past prices read back from the Data API (D-024, approved
-- 2026-12-13). Measurement only (D-021 stage 1). Append-only, like the forecast ledger.
-- Markets are stored in soren.polymarket_markets (0006), shared with the live collector.

-- One row per market per fixed point before Polymarket's listed start.
create table soren.polymarket_history (
    id                  bigint generated always as identity primary key,
    market_ref          bigint not null references soren.polymarket_markets(id),
    fixture_id          bigint not null references soren.fixtures(id),
    point_name          text not null check (point_name in ('t24h', 't3h', 't1h', 'close')),
    game_start_utc      timestamptz not null,   -- Polymarket's listed start
    as_of               timestamptz not null,   -- the time asked for
    price_ts            timestamptz,            -- the time of the point returned
    price               numeric(6, 4) check (price between 0 and 1),  -- NULL: none usable
    resolution_seconds  integer,
    note                text,                   -- why price is NULL, when it is
    snapshot_id         bigint not null references soren.source_snapshots(id),
    recorded_at         timestamptz not null default now(),
    check (price is null or price_ts < game_start_utc),
    unique (market_ref, point_name)
);
create index on soren.polymarket_history (fixture_id);

create trigger polymarket_history_no_update before update or delete on soren.polymarket_history
    for each row execute function soren.forbid_mutation();
create trigger polymarket_history_no_truncate before truncate on soren.polymarket_history
    for each statement execute function soren.forbid_mutation();

alter table soren.polymarket_history enable row level security;

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    grant select, insert on soren.polymarket_history to soren_app;
    drop policy if exists soren_app_all on soren.polymarket_history;
    create policy soren_app_all on soren.polymarket_history for all to soren_app
        using (true) with check (true);
    grant usage, select on all sequences in schema soren to soren_app;
end $$;
