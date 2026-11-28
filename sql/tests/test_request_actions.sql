-- Test who may do what (sql/request_actions.sql), step by step, with expected vs actual.
-- Safe to re-run: earlier action tests (requested_by starts with 'ACTION TEST') are deleted first.
--   S = a STAT stock request.   R = a Regular non-stock request over the approval limit.

delete from pages          where request_id in (select request_id from requests where requested_by like 'ACTION TEST%');
delete from request_events where request_id in (select request_id from requests where requested_by like 'ACTION TEST%');
delete from requests       where requested_by like 'ACTION TEST%';

insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role, stat_reason)
select (select unit_id from units where unit_code = 'ICU'),
       (select min(item_id) from items where item_type = 'STOCK'),
       5, 'EA', 'STAT', 'DIRECT', 'ACTION TEST S', 'NURSE', 'PATIENT_WAITING';

insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role)
select (select unit_id from units where unit_code = '4W'), c.item_id,
       ceil(1500 / (c.base_units_per_uom * i.unit_price))::integer, c.uom,
       'REGULAR', 'DIRECT', 'ACTION TEST R', 'NURSE'
from uom_conversions c join items i on i.item_id = c.item_id
where i.item_type = 'NON_STOCK'
order by c.base_units_per_uom * i.unit_price desc
limit 1;

create temp table results (step integer, what text, expected text, actual text);

-- Shorthands for the two test requests' ids and "which buttons can this role see".
create temp view s as select request_id as id from requests where requested_by = 'ACTION TEST S';
create temp view r as select request_id as id from requests where requested_by = 'ACTION TEST R';

insert into results select 1, 'S: buttons a Nurse sees', 'none',
    coalesce((select string_agg(action, ', ' order by action) from allowed_actions((select id from s), 'NURSE')), 'none');
insert into results select 2, 'S: buttons Dispatch sees', 'ACKNOWLEDGE, FULFILL',
    (select string_agg(action, ', ' order by action) from allowed_actions((select id from s), 'DISPATCH'));
insert into results select 3, 'S: Dispatch acknowledges', 'ACKNOWLEDGED',
    act_on_request((select id from s), 'ACKNOWLEDGE', 'DISPATCH');
insert into results select 4, 'S: Dispatch delivers', 'FULFILLED',
    act_on_request((select id from s), 'FULFILL', 'DISPATCH');
insert into results select 5, 'S: buttons Buyer sees after delivery', 'STAT_JUSTIFIED, STAT_NOT_JUSTIFIED',
    (select string_agg(action, ', ' order by action) from allowed_actions((select id from s), 'BUYER'));
insert into results select 6, 'S: Buyer reviews: STAT justified (status unchanged)', 'FULFILLED',
    act_on_request((select id from s), 'STAT_JUSTIFIED', 'BUYER');
insert into results select 7, 'S: buttons Buyer sees after review', 'none',
    coalesce((select string_agg(action, ', ' order by action) from allowed_actions((select id from s), 'BUYER')), 'none');
insert into results select 8, 'R: buttons Buyer sees', 'APPROVE, REJECT',
    (select string_agg(action, ', ' order by action) from allowed_actions((select id from r), 'BUYER'));

-- 9: Dispatch tries to approve. The database must refuse.
do $$
begin
    perform act_on_request((select id from r), 'APPROVE', 'DISPATCH');
    insert into results values (9, 'R: Dispatch tries to approve', 'refused', 'ALLOWED (wrong!)');
exception when others then
    insert into results values (9, 'R: Dispatch tries to approve', 'refused', 'refused');
end $$;

insert into results select 10, 'R: Buyer approves', 'APPROVED',
    act_on_request((select id from r), 'APPROVE', 'BUYER');

select step, what, expected, actual,
       case when expected = actual then '✅' else '❌' end as ok
from results order by step;
