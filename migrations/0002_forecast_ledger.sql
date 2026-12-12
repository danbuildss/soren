-- Soren 0002: append-only forecast ledger.
-- Enforced in the database, not just the application:
--   * forecasts, resolutions and evaluations can never be UPDATEd, DELETEd or TRUNCATEd;
--   * a 'live' forecast is stamped with the database clock and rejected at/after kickoff;
--   * a 'backtest' forecast must declare a training cutoff strictly before kickoff;
--   * probabilities must lie in [0, 1] and sum to 1.

create table soren.model_versions (
    id          text primary key,              -- e.g. 'dixon-coles@0.1.0'
    family      text not null,                 -- 'league-frequency' | 'elo' | 'dixon-coles'
    version     text not null,
    params      jsonb not null default '{}'::jsonb,
    code_sha    text,
    status      text not null default 'experimental'
                check (status in ('experimental', 'production', 'retired')),
    created_at  timestamptz not null default now()
);

create table soren.forecasts (
    id                   bigint generated always as identity primary key,
    fixture_id           bigint not null references soren.fixtures(id),
    model_version_id     text not null references soren.model_versions(id),
    kind                 text not null check (kind in ('live', 'backtest')),
    revision             int not null default 1 check (revision >= 1),
    supersedes_id        bigint references soren.forecasts(id),
    generated_at         timestamptz not null default now(),
    training_cutoff      timestamptz not null,
    abstained            boolean not null default false,
    abstain_reason       text,
    p_home               double precision,
    p_draw               double precision,
    p_away               double precision,
    markets              jsonb not null default '{}'::jsonb,  -- totals, btts, scorelines
    feature_availability jsonb not null default '{}'::jsonb,
    data_snapshot_refs   jsonb not null default '[]'::jsonb,
    created_at           timestamptz not null default now(),
    unique (fixture_id, model_version_id, kind, revision),
    check (abstained = (abstain_reason is not null)),
    check (abstained or (p_home is not null and p_draw is not null and p_away is not null)),
    check (p_home is null or (p_home between 0 and 1 and p_draw between 0 and 1
                              and p_away between 0 and 1
                              and abs(p_home + p_draw + p_away - 1) < 1e-6)),
    check (training_cutoff <= generated_at or kind = 'backtest')
);
create index on soren.forecasts (fixture_id);

create function soren.forbid_mutation() returns trigger language plpgsql as $$
begin
    raise exception 'soren.% is append-only: % is not allowed', tg_table_name, tg_op
        using errcode = 'P0001';
end $$;

create function soren.check_forecast_timing() returns trigger language plpgsql as $$
declare
    k timestamptz;
    kd date;
begin
    select kickoff_utc, kickoff_date into k, kd from soren.fixtures where id = new.fixture_id;
    if new.kind = 'live' then
        new.generated_at := now();   -- the client cannot choose the timestamp
        new.created_at := now();
        if k is null then
            raise exception 'live forecast rejected: fixture % has no confirmed kickoff time',
                new.fixture_id;
        end if;
        if now() >= k then
            raise exception 'live forecast rejected: fixture % kicked off at %', new.fixture_id, k;
        end if;
    else
        -- Backtest: no information from the match day or later may be used.
        if new.training_cutoff >= coalesce(k, kd::timestamptz) then
            raise exception 'backtest forecast rejected: training cutoff % is not before kickoff',
                new.training_cutoff;
        end if;
    end if;
    if (new.revision = 1) <> (new.supersedes_id is null) then
        raise exception 'revision 1 must not supersede anything; revision % must supersede %',
            new.revision, new.revision - 1;
    end if;
    if new.supersedes_id is not null and not exists (
        select 1 from soren.forecasts f
        where f.id = new.supersedes_id and f.fixture_id = new.fixture_id
          and f.model_version_id = new.model_version_id and f.kind = new.kind
          and f.revision = new.revision - 1
    ) then
        raise exception 'revision % must supersede revision % of the same fixture/model/kind',
            new.revision, new.revision - 1;
    end if;
    return new;
end $$;

create trigger forecasts_timing before insert on soren.forecasts
    for each row execute function soren.check_forecast_timing();
create trigger forecasts_no_update before update or delete on soren.forecasts
    for each row execute function soren.forbid_mutation();
create trigger forecasts_no_truncate before truncate on soren.forecasts
    for each statement execute function soren.forbid_mutation();

-- Verified outcomes. Corrections are new rows that supersede old ones.
create table soren.resolutions (
    id            bigint generated always as identity primary key,
    fixture_id    bigint not null references soren.fixtures(id),
    outcome       text not null check (outcome in (
                    'home', 'draw', 'away', 'postponed', 'abandoned', 'cancelled')),
    home_goals    smallint,
    away_goals    smallint,
    verified_by   jsonb not null,               -- [{provider, snapshot_id}, ...]
    supersedes_id bigint references soren.resolutions(id),
    resolved_at   timestamptz not null default now(),
    check ((outcome in ('home', 'draw', 'away')) = (home_goals is not null and away_goals is not null)),
    check (outcome <> 'home' or home_goals > away_goals),
    check (outcome <> 'away' or home_goals < away_goals),
    check (outcome <> 'draw' or home_goals = away_goals)
);
create unique index on soren.resolutions (fixture_id) where supersedes_id is null;

create trigger resolutions_no_update before update or delete on soren.resolutions
    for each row execute function soren.forbid_mutation();
create trigger resolutions_no_truncate before truncate on soren.resolutions
    for each statement execute function soren.forbid_mutation();

create table soren.evaluations (
    id            bigint generated always as identity primary key,
    forecast_id   bigint not null references soren.forecasts(id),
    resolution_id bigint not null references soren.resolutions(id),
    brier         double precision not null,
    log_loss      double precision not null,
    rps           double precision not null,
    evaluated_at  timestamptz not null default now(),
    unique (forecast_id, resolution_id)
);
create trigger evaluations_no_update before update or delete on soren.evaluations
    for each row execute function soren.forbid_mutation();

alter table soren.model_versions enable row level security;
alter table soren.forecasts enable row level security;
alter table soren.resolutions enable row level security;
alter table soren.evaluations enable row level security;
