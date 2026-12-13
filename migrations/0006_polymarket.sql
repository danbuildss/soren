-- Soren 0006: Polymarket match prices, read-only (D-023, approved 2026-12-13).
-- Measurement only (D-021 stage 1): prices are compared with Pinnacle and with results,
-- never used as a model input. Append-only, like the forecast ledger.

-- One row per Polymarket outcome market (home win / draw / away win) linked to a fixture.
create table soren.polymarket_markets (
    id              bigint generated always as identity primary key,
    fixture_id      bigint not null references soren.fixtures(id),
    outcome         text not null check (outcome in ('home', 'draw', 'away')),
    market_id       text not null unique,      -- Gamma market id
    condition_id    text,
    token_yes       text not null,             -- CLOB token id of the "Yes" side
    event_id        text not null,
    event_slug      text,
    question        text not null,
    rules           text not null,             -- resolution text, word for word (untrusted)
    rules_sha256    text not null,
    game_start_utc  timestamptz,               -- Polymarket's own kickoff time
    fee_schedule    jsonb,                     -- as published when first seen
    snapshot_id     bigint not null references soren.source_snapshots(id),
    first_seen_at   timestamptz not null default now(),
    unique (fixture_id, outcome, market_id)
);
create index on soren.polymarket_markets (fixture_id);

-- One row per market per snapshot window before kickoff.
create table soren.polymarket_quotes (
    id                   bigint generated always as identity primary key,
    market_ref           bigint not null references soren.polymarket_markets(id),
    fixture_id           bigint not null references soren.fixtures(id),
    window_name          text not null check (window_name in ('t24h', 't3h', 't1h', 'close')),
    seen_at              timestamptz not null,
    minutes_to_kickoff   numeric(8, 1) not null,
    best_bid             numeric(6, 4) check (best_bid between 0 and 1),
    best_ask             numeric(6, 4) check (best_ask between 0 and 1),
    mid                  numeric(6, 4) check (mid between 0 and 1),
    last_trade           numeric(6, 4) check (last_trade between 0 and 1),
    bid_size             numeric(14, 2),      -- shares at the best bid
    ask_size             numeric(14, 2),      -- shares at the best ask
    bid_depth_2c         numeric(14, 2),      -- shares within 2 cents of the best bid
    ask_depth_2c         numeric(14, 2),
    book_hash            text,
    snapshot_id          bigint not null references soren.source_snapshots(id),
    recorded_at          timestamptz not null default now(),
    unique (market_ref, window_name)
);
create index on soren.polymarket_quotes (fixture_id);

create trigger polymarket_markets_no_update before update or delete on soren.polymarket_markets
    for each row execute function soren.forbid_mutation();
create trigger polymarket_markets_no_truncate before truncate on soren.polymarket_markets
    for each statement execute function soren.forbid_mutation();
create trigger polymarket_quotes_no_update before update or delete on soren.polymarket_quotes
    for each row execute function soren.forbid_mutation();
create trigger polymarket_quotes_no_truncate before truncate on soren.polymarket_quotes
    for each statement execute function soren.forbid_mutation();

alter table soren.polymarket_markets enable row level security;
alter table soren.polymarket_quotes enable row level security;

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    grant select, insert on soren.polymarket_markets, soren.polymarket_quotes to soren_app;
    drop policy if exists soren_app_all on soren.polymarket_markets;
    create policy soren_app_all on soren.polymarket_markets for all to soren_app
        using (true) with check (true);
    drop policy if exists soren_app_all on soren.polymarket_quotes;
    create policy soren_app_all on soren.polymarket_quotes for all to soren_app
        using (true) with check (true);
    grant usage, select on all sequences in schema soren to soren_app;
end $$;
