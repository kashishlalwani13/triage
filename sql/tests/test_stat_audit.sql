-- Test the STAT audit (reason in sql/schema.sql, verdict in sql/request_actions.sql), with expected vs actual.
-- STAT is never blocked for being STAT, but it must say why, and a Buyer judges that reason afterwards.
-- Rolled back by run_sql.py after the result is printed, so it leaves nothing behind.
--   A = a STAT with a reason, judged "not STAT-worthy".   B = a STAT with a reason, judged "justified".

create temp table results (step integer, what text, expected text, actual text);

-- Try one insert and record whether the database accepted or refused it.
create function pg_temp.try_insert(p_step int, p_what text, p_type text, p_reason text, p_note text, p_expected text)
returns void language plpgsql as $$
begin
    insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role,
                          stat_reason, stat_reason_note)
    values ((select unit_id from units where unit_code = 'ICU'), (select min(item_id) from items where item_type = 'STOCK'),
            1, 'EA', p_type, 'DIRECT', 'AUDIT TEST ' || p_step, 'NURSE', p_reason, p_note);
    insert into results values (p_step, p_what, p_expected, 'accepted');
exception when check_violation then
    insert into results values (p_step, p_what, p_expected, 'refused');
end $$;

-- 1-5: what a STAT must carry.
select pg_temp.try_insert(1, 'STAT with no reason',              'STAT',    null,              null, 'refused');
select pg_temp.try_insert(2, 'STAT, reason Other, no note',      'STAT',    'OTHER',           '  ', 'refused');
select pg_temp.try_insert(3, 'Regular with a STAT reason',       'REGULAR', 'PATIENT_WAITING', null, 'refused');
select pg_temp.try_insert(4, 'STAT, reason Other, with a note',  'STAT',    'OTHER',           'Transfer leaving now', 'accepted');
select pg_temp.try_insert(5, 'STAT, reason Patient waiting',     'STAT',    'PATIENT_WAITING', null, 'accepted');
select pg_temp.try_insert(6, 'Second STAT, reason Procedure',    'STAT',    'PROCEDURE_STARTING', null, 'accepted');

create temp view a as select request_id as id from requests where requested_by = 'AUDIT TEST 5';
create temp view b as select request_id as id from requests where requested_by = 'AUDIT TEST 6';

-- 7-8: who sees the verdict buttons.
insert into results select 7, 'A: review buttons a Buyer sees', 'STAT_JUSTIFIED, STAT_NOT_JUSTIFIED',
    (select string_agg(action, ', ' order by action) from allowed_actions((select id from a), 'BUYER')
     where action like 'STAT_%');
insert into results select 8, 'A: review buttons Dispatch sees', 'none',
    coalesce((select string_agg(action, ', ' order by action) from allowed_actions((select id from a), 'DISPATCH')
              where action like 'STAT_%'), 'none');

-- 9: "Not STAT-worthy" without a note must be refused: the unit needs to know why.
do $$
begin
    perform act_on_request((select id from a), 'STAT_NOT_JUSTIFIED', 'BUYER', '   ');
    insert into results values (9, 'A: Not STAT-worthy with no note', 'refused', 'ALLOWED (wrong!)');
exception when others then
    insert into results values (9, 'A: Not STAT-worthy with no note', 'refused', 'refused');
end $$;

-- 10-12: verdicts are recorded, leave the status alone, and happen once.
insert into results select 10, 'A: Not STAT-worthy with a note (status unchanged)', 'APPROVED',
    act_on_request((select id from a), 'STAT_NOT_JUSTIFIED', 'BUYER', 'Routine restock; Emergency Replenishment fits');
insert into results select 11, 'A: review buttons after the verdict', 'none',
    coalesce((select string_agg(action, ', ' order by action) from allowed_actions((select id from a), 'BUYER')
              where action like 'STAT_%'), 'none');
select act_on_request((select id from b), 'STAT_JUSTIFIED', 'BUYER');
insert into results select 12, 'B: STAT justified, recorded as an event', 'STAT_JUSTIFIED',
    (select event_type from request_events where request_id = (select id from b) and event_type like 'STAT_%');

select step, what, expected, actual,
       case when expected = actual then '✅' else '❌' end as ok
from results order by step;
