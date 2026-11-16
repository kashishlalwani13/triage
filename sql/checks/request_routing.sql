-- Check: the 20 newest requests, how the triage desk sorted them, and the reason it wrote down.
select r.request_id, r.request_type, r.quantity || ' ' || r.uom as qty, r.route, r.status,
       (select e.note from request_events e
        where e.request_id = r.request_id and e.event_type = 'TRIAGED') as reason,
       coalesce((select string_agg('L' || p.level || ' ' || p.paged_role, ', ') from pages p
                 where p.request_id = r.request_id), '-') as pages
from requests r
order by r.request_id desc
limit 20;
