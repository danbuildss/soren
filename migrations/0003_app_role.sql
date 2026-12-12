-- Soren 0003: least-privilege grants for the application role.
-- The role itself (with its password) is created once by a human in the Supabase SQL
-- editor — see docs/SETUP.md. This migration only grants, and is a no-op if the role
-- does not exist yet (re-run `soren db grant` after creating it).

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        raise notice 'role soren_app does not exist yet; skipping grants';
        return;
    end if;
    execute 'grant usage on schema soren to soren_app';
    execute 'grant select, insert, update on all tables in schema soren to soren_app';
    execute 'grant usage, select on all sequences in schema soren to soren_app';
    -- Ledger tables: insert + select only (triggers also block mutation for everyone).
    execute 'revoke update, delete, truncate on soren.forecasts, soren.resolutions, '
            'soren.evaluations from soren_app';
    -- App never deletes anything.
    execute 'revoke delete, truncate on all tables in schema soren from soren_app';
end $$;

-- RLS is on for every table; only soren_app gets a policy. anon/authenticated get none.
do $$
declare t record;
begin
    if not exists (select 1 from pg_roles where rolname = 'soren_app') then
        return;
    end if;
    for t in select tablename from pg_tables where schemaname = 'soren' loop
        execute format('drop policy if exists soren_app_all on soren.%I', t.tablename);
        execute format(
            'create policy soren_app_all on soren.%I for all to soren_app using (true) with check (true)',
            t.tablename);
    end loop;
end $$;
