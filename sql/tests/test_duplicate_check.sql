-- Test the possible-duplicate check (sql/duplicate_check.sql) with expected vs actual.
-- Safe to re-run: earlier duplicate tests (requested_by starts with 'DUP TEST') are deleted first.

delete from pages          where request_id in (select request_id from requests where requested_by like 'DUP TEST%');
delete from request_events where request_id in (select request_id from requests where requested_by like 'DUP TEST%');
delete from requests       where requested_by like 'DUP TEST%';

-- One open Regular request: ICU, the first stock item, 2 EA.
insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role)
select (select unit_id from units where unit_code = 'ICU'), (select min(item_id) from items where item_type = 'STOCK'),
       2, 'EA', 'REGULAR', 'DIRECT', 'DUP TEST', 'NURSE';

create temp table results (step integer, what text, expected text, actual text);
create temp view t as
select request_id as id, unit_id, item_id from requests where requested_by = 'DUP TEST';

insert into results select 1, 'Same unit, item, size and type', 'found',
    case when exists (select 1 from t, find_duplicate_request(t.unit_id, t.item_id, 'EA', 'REGULAR') d
                      where d.request_id = t.id) then 'found' else 'none' end;
insert into results select 2, 'Different size (BX instead of EA)', 'none',
    case when exists (select 1 from t, find_duplicate_request(t.unit_id, t.item_id, 'BX', 'REGULAR') d
                      where d.request_id = t.id) then 'found' else 'none' end;
insert into results select 3, 'Different type (STAT instead of Regular)', 'none',
    case when exists (select 1 from t, find_duplicate_request(t.unit_id, t.item_id, 'EA', 'STAT') d
                      where d.request_id = t.id) then 'found' else 'none' end;
insert into results select 4, 'Different unit', 'none',
    case when exists (select 1 from t, units u, find_duplicate_request(u.unit_id, t.item_id, 'EA', 'REGULAR') d
                      where u.unit_id <> t.unit_id and d.request_id = t.id) then 'found' else 'none' end;

-- 5: the earlier request is older than the window (time travel: 31 minutes ago).
update requests set submitted_at = now() - interval '31 minutes' where requested_by = 'DUP TEST';
insert into results select 5, 'Same request, but 31 min old', 'none',
    case when exists (select 1 from t, find_duplicate_request(t.unit_id, t.item_id, 'EA', 'REGULAR') d
                      where d.request_id = t.id) then 'found' else 'none' end;

-- 6: recent again, but already delivered (closed).
update requests set submitted_at = now() - interval '2 minutes', status = 'FULFILLED' where requested_by = 'DUP TEST';
insert into results select 6, 'Same request, but already delivered', 'none',
    case when exists (select 1 from t, find_duplicate_request(t.unit_id, t.item_id, 'EA', 'REGULAR') d
                      where d.request_id = t.id) then 'found' else 'none' end;

select step, what, expected, actual,
       case when expected = actual then 'Pass' else 'FAIL' end as result
from results order by step;
