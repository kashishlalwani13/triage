-- Exceptions by reason code, with vs without unit conversion (plus the lines that matched only after conversion).
-- The dashboard's "Exceptions by reason" chart comes from this query.

select reason_code,
       count(*) filter (where normalized)     as with_conversion,
       count(*) filter (where not normalized) as without_conversion
from match_results
where is_exception or reason_code = 'UOM_CONVERTED'
group by reason_code
order by reason_code;
