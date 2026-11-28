-- STAT audit by unit: how often each unit's STATs were judged not STAT-worthy by the Buyer's after-the-fact review.
-- STAT is never blocked at submit; this is how misuse is found instead. Two stages, both from config/settings.yaml:
--   1. Evidence: once a unit has stat_audit.min_reviews reviewed STATs (5), it's flagged REVIEW when more than
--      stat_audit.not_justified_share (25%) were not STAT-worthy, otherwise OK.
--   2. Screening, before there's enough evidence: a unit with at least flags.stat_overuse_min_requests requests (20)
--      and a STAT share above flags.stat_overuse_share (20%) is HIGH_SHARE: review more of its STATs.
--   Otherwise TOO_FEW. A flag is a prompt for a conversation with the unit, not proof of misuse.
-- The dashboard's "STAT audit by unit" table comes from this query.

with per_unit as (
    select u.unit_id, u.unit_code || ' · ' || u.unit_name as unit,
           count(r.request_id) as requests,
           count(r.request_id) filter (where r.request_type = 'STAT') as stat,
           count(v.event_type) as reviewed,
           count(v.event_type) filter (where v.event_type = 'STAT_NOT_JUSTIFIED') as not_justified
    from units u
    left join requests r on r.unit_id = u.unit_id
    left join request_events v                 -- at most one verdict per request (enforced by allowed_actions)
           on v.request_id = r.request_id and v.event_type in ('STAT_JUSTIFIED', 'STAT_NOT_JUSTIFIED')
    group by u.unit_id, u.unit_code, u.unit_name
)
select unit, requests, stat,
       round(100.0 * stat / nullif(requests, 0), 1) as stat_pct,
       reviewed, not_justified,
       round(100.0 * not_justified / nullif(reviewed, 0), 1) as not_justified_pct,
       case
           when reviewed >= setting('stat_audit.min_reviews')::int then
               case when 1.0 * not_justified / reviewed > setting('stat_audit.not_justified_share')::numeric
                    then 'REVIEW' else 'OK' end
           when requests >= setting('flags.stat_overuse_min_requests')::int
                and 1.0 * stat / requests > setting('flags.stat_overuse_share')::numeric then 'HIGH_SHARE'
           else 'TOO_FEW'
       end as flag
from per_unit
order by not_justified_pct desc nulls last, stat_pct desc nulls last;
