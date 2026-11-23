-- The escalation clock's logic. Triggers react to changes, but time passing is not a change,
-- so pg_cron calls escalate_stat_requests() every 10 seconds (sql/schedule.sql).
--
-- STAT ladder (times from config/settings.yaml):
--   Level 1  Dispatch       paged when the request arrives (sql/request_rules.sql)
--   Level 2  Buyer          if Dispatch hasn't acknowledged within 5 min
--   Level 3  On-Call Admin  if the request isn't resolved within 15 min
-- Also defines the request_sla view: on track / at risk / breached for every open request.
-- Requires sql/request_rules.sql (for setting()). Safe to re-run.


-- A request is open until it's fulfilled, expedited, rejected or cancelled.
create or replace function is_open(status text) returns boolean
language sql immutable as $$
    select status in ('SUBMITTED', 'PENDING_APPROVAL', 'APPROVED', 'ACKNOWLEDGED')
$$;


-- Minutes since a moment, on the simulation clock.
-- With clock.seconds_per_minute = 60 this is real time; with 1, every second counts as a minute (live demo).
create or replace function elapsed_minutes(since timestamptz) returns numeric
language sql stable as $$
    select extract(epoch from now() - since) / setting('clock.seconds_per_minute')::numeric
$$;


-- One page per level per request, enforced by the database. Even if two clocks ran at once,
-- nobody gets paged twice for the same thing.
create unique index if not exists pages_one_per_level on pages (request_id, level);


-- Page someone and write it in the request's history. Returns true if a new page was sent.
create or replace function send_page(p_request_id bigint, p_level integer, p_role text, p_reason text)
returns boolean
language plpgsql as $$
begin
    insert into pages (request_id, level, paged_role, reason)
    values (p_request_id, p_level, p_role, p_reason)
    on conflict (request_id, level) do nothing;

    if not found then
        return false;   -- this level was already paged
    end if;

    insert into request_events (request_id, event_type, actor_role, note)
    values (p_request_id, 'ESCALATED', 'SYSTEM', format('Paged level %s %s: %s', p_level, p_role, p_reason));
    return true;
end $$;


-- Climb the ladder for every overdue STAT request. Returns the number of pages sent.
create or replace function escalate_stat_requests() returns integer
language plpgsql as $$
declare
    buyer_after   text    := setting('escalation.page_buyer_after_min');
    on_call_after text    := setting('escalation.page_on_call_after_min');
    pages_sent    integer := 0;
    overdue       record;
begin
    -- Level 2: Dispatch hasn't acknowledged in time -> page the Buyer.
    -- Skipped when a higher level was already paged (e.g. after-hours STAT went straight to level 3).
    for overdue in
        select r.request_id from requests r
        where r.request_type = 'STAT'
          and r.status in ('SUBMITTED', 'PENDING_APPROVAL', 'APPROVED')   -- open, not yet acknowledged
          and elapsed_minutes(r.submitted_at) >= buyer_after::numeric
          and not exists (select 1 from pages p where p.request_id = r.request_id and p.level >= 2)
    loop
        if send_page(overdue.request_id, 2, 'BUYER', format('Not acknowledged by Dispatch in %s min', buyer_after)) then
            pages_sent := pages_sent + 1;
        end if;
    end loop;

    -- Level 3: still not resolved -> page the On-Call Admin (acknowledged or not).
    for overdue in
        select r.request_id from requests r
        where r.request_type = 'STAT'
          and is_open(r.status)
          and elapsed_minutes(r.submitted_at) >= on_call_after::numeric
          and not exists (select 1 from pages p where p.request_id = r.request_id and p.level = 3)
    loop
        if send_page(overdue.request_id, 3, 'ON_CALL_ADMIN', format('Not resolved in %s min', on_call_after)) then
            pages_sent := pages_sent + 1;
        end if;
    end loop;

    return pages_sent;
end $$;


-- Live traffic light for every open request: how much of its target time is used up.
-- Target by type: targets_min.stat / emergency_replenishment / regular in the settings.
create or replace view request_sla as
select r.request_id, r.request_type, r.status, r.submitted_at,
       t.target_min,
       round(elapsed_minutes(r.submitted_at), 1) as elapsed_min,
       case
           when elapsed_minutes(r.submitted_at) >= t.target_min * setting('flags.breached_share')::numeric then 'BREACHED'
           when elapsed_minutes(r.submitted_at) >= t.target_min * setting('flags.at_risk_share')::numeric then 'AT_RISK'
           else 'ON_TRACK'
       end as sla_flag,
       (select max(p.level) from pages p where p.request_id = r.request_id) as highest_page_level
from requests r
cross join lateral (
    select setting('targets_min.' || lower(r.request_type))::numeric as target_min
) t
where is_open(r.status);
