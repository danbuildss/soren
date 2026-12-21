-- Soren 0009: team news from the free FPL feed (D-029, approved 2026-12-21).
-- Information only: shown next to Soren's numbers, never used by the models.
-- Append-only: a new row is stored only when a player's status, chance, news or minutes
-- change, so the history of what was known, and when, is kept.

create table soren.player_availability (
    id            bigint generated always as identity primary key,
    season_id     bigint not null references soren.seasons(id),
    team_id       text not null references soren.teams(id),
    provider      text not null default 'fpl' check (provider = 'fpl'),
    player_key    text not null check (player_key ~ '^[0-9]{1,7}$'),   -- FPL element id
    player_name   text not null check (length(player_name) between 1 and 60),
    status        text not null check (status in ('a', 'd', 'i', 's', 'u', 'n')),
    chance_next   smallint check (chance_next between 0 and 100),
    news          text not null default '' check (length(news) <= 200),  -- untrusted text
    news_added    timestamptz,
    minutes       integer not null check (minutes between 0 and 10000),
    team_games    smallint not null check (team_games between 0 and 60),
    observed_at   timestamptz not null default now()
);
create index on soren.player_availability (season_id, player_key, observed_at desc);
create index on soren.player_availability (team_id, observed_at desc);

create trigger player_availability_no_update before update or delete
    on soren.player_availability for each row execute function soren.forbid_mutation();
create trigger player_availability_no_truncate before truncate
    on soren.player_availability for each statement execute function soren.forbid_mutation();

alter table soren.player_availability enable row level security;

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    -- Insert and read only: the history cannot be rewritten by the app.
    execute 'revoke update, delete on soren.player_availability from soren_app';
    execute 'grant select, insert on soren.player_availability to soren_app';
    execute 'drop policy if exists soren_app_all on soren.player_availability';
    execute 'create policy soren_app_all on soren.player_availability for all to soren_app '
            'using (true) with check (true)';
    execute 'grant usage, select on all sequences in schema soren to soren_app';
end $$;
