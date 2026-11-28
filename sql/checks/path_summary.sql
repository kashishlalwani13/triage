-- One row per path from the simulation (src/call_center_sim.py): how many calls the agents take, how fast a STAT
-- reaches the ERP, and how often an item or unit is entered wrongly. SYNTHETIC: phone-side timings and error rates
-- are assumptions in config/settings.yaml; they illustrate the routing, they don't measure a real call center.
-- The dashboard's path cards come from this query.
--   CALL_CENTER = everything by phone (the process Triage replaces)
--   MIXED       = STAT by phone, everything else by the form (the recommended setup)
--   DIRECT      = everything by the form

select path,
       count(*) as requests,
       count(*) filter (where path = 'CALL_CENTER' or (path = 'MIXED' and request_type = 'STAT')) as phone_calls,
       round((percentile_cont(0.5) within group (order by minutes_to_erp)
              filter (where request_type = 'STAT'))::numeric, 1) as stat_median_min_to_erp,
       round((percentile_cont(0.9) within group (order by minutes_to_erp)
              filter (where request_type = 'STAT'))::numeric, 1) as stat_p90_min_to_erp,
       round(100.0 * count(*) filter (where target_met) / count(*), 1) as target_met_pct,
       round(100.0 * count(*) filter (where entry_error in ('WRONG_ITEM', 'WRONG_UOM')) / count(*), 1)
           as item_or_unit_error_pct
from call_center_sim_results
group by path
order by case path when 'CALL_CENTER' then 1 when 'MIXED' then 2 else 3 end;
