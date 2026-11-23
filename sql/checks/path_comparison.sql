-- Direct vs call-center path, from the simulation (src/call_center_sim.py). SYNTHETIC: phone-side timings and
-- error rates are assumptions in config/settings.yaml. The dashboard's path comparison comes from this query.

select request_type,
       path,
       count(*)                                                                         as requests,
       round(percentile_cont(0.5) within group (order by minutes_to_erp)::numeric, 1)   as median_min_to_erp,
       round(percentile_cont(0.9) within group (order by minutes_to_erp)::numeric, 1)   as p90_min_to_erp,
       round(100.0 * count(*) filter (where target_met) / count(*), 1)                  as target_met_pct,
       round(100.0 * count(*) filter (where entry_error in ('WRONG_ITEM', 'WRONG_UOM')) / count(*), 1)
                                                                                        as item_or_unit_error_pct,
       round(100.0 * count(*) filter (where entry_error is not null) / count(*), 1)     as any_error_pct
from call_center_sim_results
group by request_type, path
order by case request_type when 'STAT' then 1 when 'EMERGENCY_REPLENISHMENT' then 2 else 3 end, path desc;
