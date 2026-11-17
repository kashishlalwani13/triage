-- Lock the database's public web API.
-- Supabase exposes tables, views and functions over a REST API to two built-in roles:
-- "anon" (anyone holding the project's public key) and "authenticated" (logged-in API users).
-- Triage doesn't use that API: the app and pg_cron connect directly with the private connection
-- string, as the table owner. So we remove the API roles' access to everything.
-- Safe to re-run. When the mock ERP integration needs one REST function, grant that one function explicitly.

-- 1. Row Level Security on every table. With no policies, the API roles can read or change no rows.
--    The table owner (our app's connection) is not affected.
do $$
declare
    t record;
begin
    for t in select tablename from pg_tables where schemaname = 'public' loop
        execute format('alter table public.%I enable row level security', t.tablename);
    end loop;
end $$;

-- 2. Views and functions don't follow table RLS, so also take away the API roles' permissions directly.
revoke all on all tables    in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke all on all functions in schema public from anon, authenticated;
-- Postgres lets every role ("public") run new functions by default; the API roles inherit that, so remove it too.
revoke execute on all functions in schema public from public;

-- 3. Same for anything created later, so a new table or function isn't exposed by default.
alter default privileges in schema public revoke all on tables    from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke all on functions from anon, authenticated;
alter default privileges in schema public revoke execute on functions from public;

-- Show the result: every table should have RLS on, and the API roles should have no table access.
select c.relname                                        as table_name,
       c.relrowsecurity                                 as rls_on,
       has_table_privilege('anon', c.oid, 'select')     as anon_can_read
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind in ('r', 'v')
order by c.relkind, c.relname;
