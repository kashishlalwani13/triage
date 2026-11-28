-- Refresh the demo board: make stale open requests look recent again, without deleting anything.
--
-- Why: a demo request left open for days is "breached", so after a quiet week every card on the board is red, and
-- when everything looks urgent nothing does. refresh_demo() moves each STALE open request (submitted more than a
-- day ago) so the board shows a realistic mix: in turn 10%, 35%, 65% and 130% of its target time has passed
-- (on track, on track, at risk, breached). Requests from the last day are left alone, so a visitor's own request is
-- never moved.
--
-- Each request's events and pages move by the same amount, so their order is kept. Pages that would now lie in the
-- future are removed; the escalation schedule (pg_cron, every 10 s) sends them again when they are really due.
-- Only open requests change. Closed requests, ERP records and invoices are not touched.
--
-- Runs every morning on a schedule (sql/schedule.sql). By hand:  python src/run_sql.py sql/refresh_demo.sql

create or replace function refresh_demo() returns integer
language plpgsql as $$
declare
    moved integer;
begin
    create temp table shifted on commit drop as
    select s.request_id,
           -- How far back the request should start, in real time (the simulation clock may run faster).
           now() - s.target_min * (array[0.10, 0.35, 0.65, 1.30])[1 + (row_number() over (order by s.request_id) - 1) % 4]
                 * interval '1 minute' * setting('clock.seconds_per_minute')::numeric / 60
             - s.submitted_at as shift
    from request_sla s                              -- the view lists open requests only
    where s.submitted_at < now() - interval '1 day';
    get diagnostics moved = row_count;

    update requests r set submitted_at = r.submitted_at + x.shift from shifted x where x.request_id = r.request_id;
    update request_events e set created_at = least(e.created_at + x.shift, now())
    from shifted x where x.request_id = e.request_id;
    update pages p set paged_at = p.paged_at + x.shift from shifted x where x.request_id = p.request_id;
    delete from pages p using shifted x where p.request_id = x.request_id and p.paged_at > now();
    drop table shifted;
    return moved;
end $$;

-- Locked like every other function: not callable through the public web API.
revoke execute on function refresh_demo() from public, anon, authenticated;

-- Refresh now and show the board.
select refresh_demo() as requests_refreshed;
select s.request_id as "#", s.request_type as type, s.status, round(s.elapsed_min) as open_min, s.target_min,
       s.sla_flag, s.highest_page_level as paged_level
from request_sla s
order by s.request_id;
