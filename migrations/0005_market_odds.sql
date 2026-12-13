-- Soren 0005: bookmaker market prices as an evaluation yardstick (D-016, approved
-- 2026-12-13). Odds are never a model input. Append-only, like the forecast ledger.

create table soren.market_odds (
    id           bigint generated always as identity primary key,
    fixture_id   bigint not null references soren.fixtures(id),
    provider     text not null,          -- where the prices came from, e.g. football_data_uk
    source       text not null,          -- which prices, e.g. pinnacle_closing, average_pre
    timing       text not null check (timing in ('closing', 'pre')),
    odds_home    numeric(8, 3) not null check (odds_home > 1),
    odds_draw    numeric(8, 3) not null check (odds_draw > 1),
    odds_away    numeric(8, 3) not null check (odds_away > 1),
    margin       numeric(8, 5) not null,   -- bookmaker's overround (sum of 1/odds - 1)
    method       text not null,            -- how the margin was removed, e.g. shin
    p_home       numeric(9, 6) not null check (p_home between 0 and 1),
    p_draw       numeric(9, 6) not null check (p_draw between 0 and 1),
    p_away       numeric(9, 6) not null check (p_away between 0 and 1),
    snapshot_id  bigint not null references soren.source_snapshots(id),
    recorded_at  timestamptz not null default now(),
    unique (fixture_id, provider, source),
    check (abs(p_home + p_draw + p_away - 1) < 0.0001)
);
create index on soren.market_odds (source);

create trigger market_odds_no_update before update or delete on soren.market_odds
    for each row execute function soren.forbid_mutation();
create trigger market_odds_no_truncate before truncate on soren.market_odds
    for each statement execute function soren.forbid_mutation();

alter table soren.market_odds enable row level security;

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    grant select, insert on soren.market_odds to soren_app;
    drop policy if exists soren_app_all on soren.market_odds;
    create policy soren_app_all on soren.market_odds for all to soren_app
        using (true) with check (true);
    grant usage, select on all sequences in schema soren to soren_app;
end $$;
