-- Test the triage desk (sql/request_rules.sql) with 4 requests, one per rule.
-- Fixed timestamps, so the result is the same whatever time you run it.
-- Safe to re-run: earlier test requests (requested_by starts with 'TEST') are deleted first.
--
-- Expected:
--   A  Regular, stock, small            -> STOCK_REQUEST, APPROVED, no page
--   B  Regular, non-stock, over $1,000  -> REQUISITION, PENDING_APPROVAL, no page
--   C  STAT, Monday 10:00 (in hours)    -> APPROVED, page level 1 DISPATCH
--   D  STAT, Saturday 22:00 (after)     -> APPROVED, page level 3 ON_CALL_ADMIN

delete from pages          where request_id in (select request_id from requests where requested_by like 'TEST%');
delete from request_events where request_id in (select request_id from requests where requested_by like 'TEST%');
delete from requests       where requested_by like 'TEST%';

-- A: 2 eaches of the first stock item.
insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role, submitted_at)
select (select unit_id from units where unit_code = '4W'),
       (select min(item_id) from items where item_type = 'STOCK'),
       2, 'EA', 'REGULAR', 'DIRECT', 'TEST A', 'NURSE', '2026-11-16 09:00 America/Chicago';

-- B: a non-stock item in its biggest package, enough packages to cost over $1,500.
insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role, submitted_at)
select (select unit_id from units where unit_code = '4W'),
       c.item_id,
       ceil(1500 / (c.base_units_per_uom * i.unit_price))::integer, c.uom,
       'REGULAR', 'DIRECT', 'TEST B', 'NURSE', '2026-11-16 09:30 America/Chicago'
from uom_conversions c
join items i on i.item_id = c.item_id
where i.item_type = 'NON_STOCK'
order by c.base_units_per_uom * i.unit_price desc
limit 1;

-- C: STAT during business hours (Monday 10:00).
insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role, submitted_at,
                      stat_reason)
select (select unit_id from units where unit_code = 'ICU'),
       (select min(item_id) from items where category = 'IV_CATHETER'),
       5, 'EA', 'STAT', 'DIRECT', 'TEST C', 'NURSE', '2026-11-16 10:00 America/Chicago', 'PATIENT_WAITING';

-- D: STAT after hours (Saturday 22:00).
insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role, submitted_at,
                      stat_reason)
select (select unit_id from units where unit_code = 'ED'),
       (select min(item_id) from items where category = 'IV_CATHETER'),
       5, 'EA', 'STAT', 'DIRECT', 'TEST D', 'NURSE', '2026-11-14 22:00 America/Chicago', 'PATIENT_WAITING';

-- Show what the desk decided for each.
select r.requested_by as test, r.request_type, i.item_type, r.quantity || ' ' || r.uom as qty,
       round(request_cost(r.item_id, r.quantity, r.uom), 2) as cost_usd,
       r.route, r.status,
       coalesce((select string_agg('L' || p.level || ' ' || p.paged_role, ', ') from pages p
                 where p.request_id = r.request_id), '-') as pages
from requests r
join items i on i.item_id = r.item_id
where r.requested_by like 'TEST%'
order by r.requested_by;
