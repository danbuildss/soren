-- Soren 0004: private Telegram bot (D-017) and AI usage log (D-019).
-- Operational tables, not ledger: the bot may update its own state; nothing is deleted.

create table soren.telegram_state (
    key        text primary key,
    value      jsonb not null,
    updated_at timestamptz not null default now()
);

-- Every update Telegram delivered, once (update_id is Telegram's own id). Inserting
-- first and acting only when the insert happened makes handling idempotent: a repeated
-- poll can never answer the same message twice. The text of a message is not stored,
-- only its length and how it was handled.
create table soren.telegram_updates (
    update_id   bigint primary key,
    user_id     bigint,
    chat_id     bigint,
    chat_type   text,
    text_length int,
    allowed     boolean not null,
    handled_as  text,
    received_at timestamptz not null default now()
);

create table soren.telegram_sent (
    id            bigint generated always as identity primary key,
    chat_id       bigint not null,
    kind          text not null check (kind in ('reply', 'briefing', 'unknown_user')),
    update_id     bigint references soren.telegram_updates(update_id),
    briefing_date date,
    text          text not null,
    ok            boolean not null,
    error         text,
    sent_at       timestamptz not null default now(),
    check ((kind = 'briefing') = (briefing_date is not null))
);
-- One briefing per chat per day, enforced by the database.
create unique index telegram_sent_one_briefing on soren.telegram_sent (chat_id, briefing_date)
    where kind = 'briefing' and ok;
create index on soren.telegram_sent (chat_id, kind, sent_at desc);

-- Every paid AI call (D-019), with its estimated cost; the daily cap sums this table.
create table soren.ai_usage (
    id             bigint generated always as identity primary key,
    called_at      timestamptz not null default now(),
    purpose        text not null,
    provider       text not null,
    model          text not null,
    input_tokens   int,
    output_tokens  int,
    est_cost_usd   numeric(10, 6) not null check (est_cost_usd >= 0),
    ok             boolean not null,
    grounded       boolean,
    error_kind     text
);
create index on soren.ai_usage (called_at);

alter table soren.telegram_state   enable row level security;
alter table soren.telegram_updates enable row level security;
alter table soren.telegram_sent    enable row level security;
alter table soren.ai_usage         enable row level security;

-- Same least-privilege grants as 0003 for the new tables (0003 re-runs on every migrate,
-- but runs before this file on a fresh database).
do $$
declare t text;
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    foreach t in array array['telegram_state', 'telegram_updates', 'telegram_sent', 'ai_usage'] loop
        execute format('grant select, insert, update on soren.%I to soren_app', t);
        execute format('drop policy if exists soren_app_all on soren.%I', t);
        execute format('create policy soren_app_all on soren.%I for all to soren_app '
                       'using (true) with check (true)', t);
    end loop;
    execute 'grant usage, select on all sequences in schema soren to soren_app';
end $$;
