-- Soren 0001: data foundation.
-- Everything lives in schema `soren`, which Supabase does not expose through its REST API.
-- RLS is enabled on every table with NO policies, so anon/authenticated API keys see nothing
-- even if the schema is ever exposed. The app connects as a dedicated role (see 0003).

create schema if not exists soren;

create table soren.competitions (
    code        text primary key,
    name        text not null,
    country     text not null,
    kind        text not null check (kind in ('league')),
    timezone    text not null,
    enabled     boolean not null default false,
    created_at  timestamptz not null default now()
);

create table soren.seasons (
    id               bigint generated always as identity primary key,
    competition_code text not null references soren.competitions(code),
    label            text not null check (label ~ '^\d{4}-\d{2}$'),
    unique (competition_code, label)
);

-- Canonical team identities. ids are permanent lowercase-kebab-case slugs.
create table soren.teams (
    id          text primary key check (id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name        text not null,
    created_at  timestamptz not null default now()
);

-- Explicit provider -> canonical mappings. No fuzzy matching anywhere.
create table soren.provider_mappings (
    id               bigint generated always as identity primary key,
    provider         text not null,
    entity_type      text not null check (entity_type in ('competition', 'team', 'fixture')),
    competition_code text references soren.competitions(code),
    provider_value   text not null,
    canonical_id     text not null,
    created_at       timestamptz not null default now(),
    unique nulls not distinct (provider, entity_type, competition_code, provider_value)
);

-- Raw provider payloads, content-addressed. Re-fetching identical content bumps
-- last_retrieved_at instead of storing a duplicate.
create table soren.source_snapshots (
    id                  bigint generated always as identity primary key,
    provider            text not null,
    resource            text not null,          -- e.g. 'season:en.1:2019-20'
    url                 text not null,          -- never contains credentials
    http_status         int not null,
    content_sha256      text not null check (content_sha256 ~ '^[0-9a-f]{64}$'),
    byte_size           int not null,
    payload             jsonb not null,
    response_headers    jsonb not null default '{}'::jsonb,  -- etag/last-modified subset
    source_updated_at   timestamptz,            -- provider's own timestamp, NULL if unknown
    first_retrieved_at  timestamptz not null,
    last_retrieved_at   timestamptz not null,
    retrieval_count     int not null default 1,
    unique (provider, resource, content_sha256)
);
create index on soren.source_snapshots (provider, resource, last_retrieved_at desc);

create table soren.fixtures (
    id                 bigint generated always as identity primary key,
    competition_code   text not null references soren.competitions(code),
    season_id          bigint not null references soren.seasons(id),
    home_team_id       text not null references soren.teams(id),
    away_team_id       text not null references soren.teams(id),
    round              text,
    kickoff_date       date not null,
    kickoff_utc        timestamptz,             -- NULL when no source gave a time
    status             text not null check (status in (
                         'scheduled', 'finished', 'postponed', 'abandoned', 'cancelled',
                         'result_unavailable')),
    home_goals         smallint check (home_goals between 0 and 30),
    away_goals         smallint check (away_goals between 0 and 30),
    home_goals_ht      smallint check (home_goals_ht between 0 and 30),
    away_goals_ht      smallint check (away_goals_ht between 0 and 30),
    result_snapshot_id bigint references soren.source_snapshots(id),
    created_at         timestamptz not null default now(),
    updated_at         timestamptz not null default now(),
    check (home_team_id <> away_team_id),
    check ((home_goals is null) = (away_goals is null)),
    check ((status = 'finished') = (home_goals is not null)),
    -- League fixture identity: one home/away pairing per competition season.
    unique (competition_code, season_id, home_team_id, away_team_id)
);
create index on soren.fixtures (kickoff_utc);
create index on soren.fixtures (competition_code, kickoff_date);

-- What each provider said about a fixture, per snapshot. Enables cross-provider
-- verification and keeps the history of corrections.
create table soren.fixture_observations (
    id            bigint generated always as identity primary key,
    fixture_id    bigint not null references soren.fixtures(id),
    provider      text not null,
    provider_key  text not null,
    snapshot_id   bigint not null references soren.source_snapshots(id),
    status        text not null,
    kickoff_utc   timestamptz,
    kickoff_date  date not null,
    home_goals    smallint,
    away_goals    smallint,
    home_goals_ht smallint,
    away_goals_ht smallint,
    observed_at   timestamptz not null default now(),
    unique (fixture_id, provider, snapshot_id)
);

create table soren.data_quality_issues (
    id            bigint generated always as identity primary key,
    snapshot_id   bigint references soren.source_snapshots(id),
    provider      text not null,
    competition   text not null,
    season        text not null,
    provider_key  text,
    code          text not null,
    action        text not null check (action in ('repaired', 'dropped_field', 'rejected', 'flagged')),
    detail        text not null,
    original      jsonb,
    corrected     jsonb,
    first_seen_at timestamptz not null default now(),
    last_seen_at  timestamptz not null default now(),
    unique nulls not distinct (snapshot_id, code, provider_key)
);

-- Every job execution (scheduled, manual or CLI).
create table soren.agent_runs (
    id            bigint generated always as identity primary key,
    job           text not null,
    trigger       text not null check (trigger in ('schedule', 'manual', 'cli', 'test')),
    status        text not null check (status in ('running', 'succeeded', 'failed', 'skipped')),
    params        jsonb not null default '{}'::jsonb,
    summary       jsonb not null default '{}'::jsonb,
    error_kind    text,
    error_message text,
    git_sha       text,
    started_at    timestamptz not null default now(),
    finished_at   timestamptz
);
create index on soren.agent_runs (job, started_at desc);
-- At most one running instance per job. Works through any connection pooler
-- (session advisory locks do not survive Supabase's transaction pooler).
create unique index agent_runs_one_running on soren.agent_runs (job) where status = 'running';

-- Every outbound provider request attempt. Budgets are enforced from this table.
create table soren.api_requests (
    id           bigint generated always as identity primary key,
    run_id       bigint references soren.agent_runs(id),
    provider     text not null,
    method       text not null,
    url          text not null,
    status       int,
    duration_ms  int not null,
    attempt      int not null,
    from_cache   boolean not null,
    error_kind   text,
    requested_at timestamptz not null
);
create index on soren.api_requests (provider, requested_at);

do $$
declare t record;
begin
    for t in select tablename from pg_tables where schemaname = 'soren' loop
        execute format('alter table soren.%I enable row level security', t.tablename);
    end loop;
end $$;
