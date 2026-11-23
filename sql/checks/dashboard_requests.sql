-- Requests by type and path, with the share of closed requests that met their target.
-- Closed = fulfilled or expedited. Targets come from the rule book (design choices, not hospital standards).
-- The dashboard's "Requests" table comes from this query.

with closed as (
    select r.request_type, r.path, r.submitted_at,
           (select min(e.created_at) from request_events e
            where e.request_id = r.request_id and e.event_type in ('FULFILLED', 'EXPEDITED')) as done_at,
           setting('targets_min.' || lower(r.request_type))::integer as target_min
    from requests r
)
select request_type, path,
       count(*)        as requests,
       count(done_at)  as closed,
       round(100.0 * count(*) filter (where done_at <= submitted_at + make_interval(mins => target_min))
             / nullif(count(done_at), 0), 1) as target_met_pct_of_closed
from closed
group by request_type, path
order by case request_type when 'STAT' then 1 when 'EMERGENCY_REPLENISHMENT' then 2 else 3 end, path;
