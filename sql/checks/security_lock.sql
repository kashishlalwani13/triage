-- Is the public web API locked? Every table should have row-level security on, the anon (public) role should be
-- able to read none of them, and call none of the functions.
-- Expected: tables = rls_on, anon_can_read = 0, anon_can_execute = 0.
-- (Supabase grants new functions to the web API roles, so every new function needs its own revoke.)
select count(*) as tables,
       count(*) filter (where c.relrowsecurity) as rls_on,
       count(*) filter (where has_table_privilege('anon', c.oid, 'select')) as anon_can_read,
       (select count(*) from pg_proc p join pg_namespace n2 on n2.oid = p.pronamespace
        where n2.nspname = 'public' and has_function_privilege('anon', p.oid, 'execute')) as anon_can_execute
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r';
