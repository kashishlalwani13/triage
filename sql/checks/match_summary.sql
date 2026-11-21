-- Three-way match results, side by side: with vs without unit-of-measure conversion.
-- Run after: python src/run_sql.py sql/three_way_match.sql

with counts as (
    select reason_code,
           count(*) filter (where normalized)     as with_conversion,
           count(*) filter (where not normalized) as without_conversion
    from match_results
    group by reason_code
),
false_exceptions as (
    -- Exceptions only because units differed: flagged without conversion, fine with it.
    select count(*) as avoided
    from match_results raw
    join match_results conv on conv.invoice_line_id = raw.invoice_line_id and conv.normalized
    where not raw.normalized and raw.is_exception and not conv.is_exception
)
select reason_code, with_conversion, without_conversion from counts
union all
select '-- exceptions total',
       (select count(*) from match_results where normalized and is_exception),
       (select count(*) from match_results where not normalized and is_exception)
union all
select '-- false exceptions avoided', (select avoided from false_exceptions), null
order by 1;
