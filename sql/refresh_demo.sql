-- Refresh the demo board: make the open requests look recent again, without deleting anything.
--
-- Why: a demo request left open for days is "breached", so after a quiet week every card on the board is red, and
-- when everything looks urgent nothing does. This moves each open request's clock so the board shows a realistic
-- mix again: in turn 10%, 35%, 65% and 130% of its target time has passed (on track, on track, at risk, breached).
--
-- Each request's events and pages move by the same amount, so their order is kept. Pages that would now lie in
-- the future are removed; the escalation schedule (pg_cron, every 10 s) sends them again when they are really due.
-- Only open requests change. Closed requests, ERP records and invoices are not touched.
--
-- Run:  python src/run_sql.py sql/refresh_demo.sql     (before a demo, or whenever the board turns all red)

create temp table shifted as
select s.request_id,
       -- How far back the request should start, in real time (the simulation clock may run faster than real time).
       now() - s.target_min * (array[0.10, 0.35, 0.65, 1.30])[1 + (row_number() over (order by s.request_id) - 1) % 4]
             * interval '1 minute' * setting('clock.seconds_per_minute')::numeric / 60
         - s.submitted_at as shift
from request_sla s;   -- the view lists open requests only

update requests r set submitted_at = r.submitted_at + x.shift from shifted x where x.request_id = r.request_id;
update request_events e set created_at = least(e.created_at + x.shift, now()) from shifted x where x.request_id = e.request_id;
update pages p set paged_at = p.paged_at + x.shift from shifted x where x.request_id = p.request_id;
delete from pages where paged_at > now();

-- The board after the refresh.
select s.request_id as "#", s.request_type as type, s.status, round(s.elapsed_min) as open_min, s.target_min,
       s.sla_flag, s.highest_page_level as paged_level
from request_sla s
order by s.request_id;
