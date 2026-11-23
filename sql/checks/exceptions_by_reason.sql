-- Exceptions by reason code, with vs without unit conversion. Only real exceptions: a line that matched after
-- conversion (UOM_CONVERTED) is paid, so it isn't counted here; it shows up as the gap between the two columns.
-- The dashboard's "Exceptions by reason" chart comes from this query.

select reason_code,
       count(*) filter (where normalized)     as with_conversion,
       count(*) filter (where not normalized) as without_conversion
from match_results
where is_exception
group by reason_code
order by reason_code;
