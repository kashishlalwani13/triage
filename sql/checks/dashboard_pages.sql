-- Escalation pages by level: how often STAT requests had to climb the ladder.
-- The dashboard's "Escalation pages by level" table comes from this query.

select level, paged_role as paged,
       count(*) as pages,
       count(*) filter (where paged_at > now() - interval '7 days') as last_7_days
from pages
group by level, paged_role
order by level;
