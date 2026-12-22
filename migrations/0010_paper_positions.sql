-- Soren 0010: paper positions (D-028, approved by Dan 2026-12-22).
-- Paper only: no money, no account, no orders. Dan opens a position himself with /paper;
-- Soren never opens one. Rows are append-only: a position can never be edited or deleted.
-- Results are worked out when shown, from the stored resolution and closing price.

create table soren.paper_positions (
    id                bigint generated always as identity primary key,
    user_id           bigint not null,                 -- Telegram user id (allowlisted)
    fixture_id        bigint not null references soren.fixtures(id),
    outcome           text not null check (outcome in ('home', 'draw', 'away')),
    market_ref        bigint not null references soren.polymarket_markets(id),
    stake_usd         numeric(8, 2) not null check (stake_usd >= 1 and stake_usd <= 100),
    entry_price       numeric(6, 4) not null check (entry_price > 0 and entry_price < 1),
    entry_seen_at     timestamptz not null,           -- when that price was read
    entry_source      text not null check (entry_source in ('live_book', 'stored_quote')),
    shares            numeric(14, 4) not null check (shares > 0),
    fee_usd           numeric(10, 4) not null default 0 check (fee_usd >= 0),
    snapshot_id       bigint not null references soren.source_snapshots(id),
    opened_at         timestamptz not null default now(),
    check (entry_seen_at <= opened_at + interval '1 minute'),
    check (opened_at - entry_seen_at <= interval '30 minutes')
);
create index on soren.paper_positions (user_id, opened_at);
create index on soren.paper_positions (fixture_id);

-- A position must be opened before kick-off.
create function soren.paper_before_kickoff() returns trigger language plpgsql as $$
begin
    if exists (select 1 from soren.fixtures f where f.id = new.fixture_id
               and f.kickoff_utc <= new.opened_at) then
        raise exception 'paper position after kick-off refused';
    end if;
    return new;
end $$;
create trigger paper_positions_before_kickoff before insert on soren.paper_positions
    for each row execute function soren.paper_before_kickoff();

create trigger paper_positions_no_update before update or delete on soren.paper_positions
    for each row execute function soren.forbid_mutation();
create trigger paper_positions_no_truncate before truncate on soren.paper_positions
    for each statement execute function soren.forbid_mutation();

alter table soren.paper_positions enable row level security;

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    execute 'revoke update, delete on soren.paper_positions from soren_app';
    execute 'grant select, insert on soren.paper_positions to soren_app';
    execute 'drop policy if exists soren_app_all on soren.paper_positions';
    execute 'create policy soren_app_all on soren.paper_positions for all to soren_app '
            'using (true) with check (true)';
    execute 'grant usage, select on all sequences in schema soren to soren_app';
end $$;
