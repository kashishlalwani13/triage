-- STAT share by unit, flagged above the rule book's limit (flags.stat_overuse_share, 20%), but only for units with at
-- least flags.stat_overuse_min_requests requests (20). Below that the share is noise: 2 STAT out of 5 is "40%".
-- A high share is a prompt for a conversation with the unit, not proof of misuse.
-- The dashboard's "STAT share by unit" table comes from this query. review_stat_use is empty when there are too few.

select u.unit_code || ' · ' || u.unit_name as unit,
       count(r.request_id) as requests,
       count(r.request_id) filter (where r.request_type = 'STAT') as stat,
       round(100.0 * count(r.request_id) filter (where r.request_type = 'STAT') / nullif(count(r.request_id), 0), 1)
           as stat_pct,
       case when count(r.request_id) >= setting('flags.stat_overuse_min_requests')::int
            then 100.0 * count(r.request_id) filter (where r.request_type = 'STAT') / count(r.request_id)
                 > 100 * setting('flags.stat_overuse_share')::numeric
       end as review_stat_use
from units u
left join requests r on r.unit_id = u.unit_id
group by u.unit_id, u.unit_code, u.unit_name
order by stat_pct desc nulls last;
