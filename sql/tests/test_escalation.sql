-- Test the escalation clock (sql/escalation.sql) with "time travel": STAT requests submitted minutes ago.
-- Safe to re-run: earlier clock tests (requested_by starts with 'CLOCK TEST') are deleted first.
-- Note: it also escalates any other overdue STAT request in the database, e.g. TEST C from test_request_rules.sql.
--
-- Expected after one run of the clock (pages shown in order):
--   E  2 min ago, not acknowledged             -> L1 only       (too early)
--   F  6 min ago, not acknowledged             -> L1, L2        (Buyer paged)
--   G  16 min ago, not acknowledged            -> L1, L2, L3    (Buyer and On-Call paged)
--   H  16 min ago, acknowledged, not resolved  -> L1, L3        (Dispatch responded, so no Buyer page)
--   I  20 min ago, already fulfilled           -> L1 only       (closed, nothing to do)

delete from pages          where request_id in (select request_id from requests where requested_by like 'CLOCK TEST%');
delete from request_events where request_id in (select request_id from requests where requested_by like 'CLOCK TEST%');
delete from requests       where requested_by like 'CLOCK TEST%';

insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role, submitted_at,
                      stat_reason)
select (select unit_id from units where unit_code = 'ICU'),
       (select min(item_id) from items where category = 'IV_CATHETER'),
       5, 'EA', 'STAT', 'DIRECT', 'CLOCK TEST ' || t.name, 'NURSE',
       now() - t.minutes_ago * interval '1 minute' * setting('clock.seconds_per_minute')::numeric / 60,
       'PATIENT_WAITING'
from (values ('E', 2), ('F', 6), ('G', 16), ('H', 16), ('I', 20)) as t(name, minutes_ago);

-- Same starting point whatever time you run this: Dispatch (level 1) was paged on arrival.
-- (Run at night, the trigger would have paged On-Call instead, because it would count as after hours.)
delete from pages where request_id in (select request_id from requests where requested_by like 'CLOCK TEST%');
insert into pages (request_id, level, paged_role, reason, paged_at)
select request_id, 1, 'DISPATCH', 'New STAT request', submitted_at
from requests where requested_by like 'CLOCK TEST%';

-- H: Dispatch acknowledged it. I: already fulfilled.
update requests set status = 'ACKNOWLEDGED' where requested_by = 'CLOCK TEST H';
update requests set status = 'FULFILLED'    where requested_by = 'CLOCK TEST I';

-- One tick of the clock.
select escalate_stat_requests();

-- Result next to what we expected.
select r.requested_by as test, r.status,
       (select string_agg('L' || p.level, ', ' order by p.level) from pages p where p.request_id = r.request_id) as pages,
       case r.requested_by
           when 'CLOCK TEST E' then 'L1'
           when 'CLOCK TEST F' then 'L1, L2'
           when 'CLOCK TEST G' then 'L1, L2, L3'
           when 'CLOCK TEST H' then 'L1, L3'
           when 'CLOCK TEST I' then 'L1'
       end as expected,
       s.sla_flag
from requests r
left join request_sla s on s.request_id = r.request_id
where r.requested_by like 'CLOCK TEST%'
order by r.requested_by;
