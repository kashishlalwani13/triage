-- Is the public web API locked? Every table should have row-level security on, and the anon (public) role
-- should be able to read none of them. Expected: tables = rls_on, anon_can_read = 0.
select count(*) as tables, count(*) filter (where c.relrowsecurity) as rls_on,
       count(*) filter (where has_table_privilege('anon', c.oid, 'select')) as anon_can_read
from pg_class c join pg_namespace n on n.oid = c.relnamespace where n.nspname = 'public' and c.relkind = 'r';
