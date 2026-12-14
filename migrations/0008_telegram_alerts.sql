-- Soren 0008: pre-match notes and after-match verdicts in Telegram (D-025, approved
-- 2026-12-14). Each is sent at most once per chat and match, enforced by the database.

alter table soren.telegram_sent add column if not exists fixture_id bigint
    references soren.fixtures(id);

alter table soren.telegram_sent drop constraint if exists telegram_sent_kind_check;
alter table soren.telegram_sent add constraint telegram_sent_kind_check
    check (kind in ('reply', 'briefing', 'unknown_user', 'prematch', 'verdict'));

alter table soren.telegram_sent drop constraint if exists telegram_sent_fixture_check;
alter table soren.telegram_sent add constraint telegram_sent_fixture_check
    check ((kind in ('prematch', 'verdict')) = (fixture_id is not null));

create unique index if not exists telegram_sent_one_alert
    on soren.telegram_sent (chat_id, kind, fixture_id)
    where kind in ('prematch', 'verdict') and ok;
