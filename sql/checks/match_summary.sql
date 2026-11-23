-- Three-way match results, side by side: with vs without unit-of-measure conversion.
-- The dashboard's "Invoice control" numbers come from this query.

with counts as (
    select reason_code,
           count(*) filter (where normalized)     as with_conversion,
           count(*) filter (where not normalized) as without_conversion
    from match_results
    group by reason_code
),
false_exceptions as (
    -- Exceptions only because units differed: flagged without conversion, fine with it.
    select count(*) as lines, coalesce(sum(il.quantity * il.unit_price), 0) as amount
    from match_results raw
    join match_results conv on conv.invoice_line_id = raw.invoice_line_id and conv.normalized
    join invoice_lines il   on il.invoice_line_id = raw.invoice_line_id
    where not raw.normalized and raw.is_exception and not conv.is_exception
)
select reason_code, with_conversion::numeric, without_conversion::numeric from counts
union all
select '-- exceptions total',
       (select count(*) from match_results where normalized and is_exception),
       (select count(*) from match_results where not normalized and is_exception)
union all
select '-- false exceptions avoided', (select lines from false_exceptions), null
union all
select '-- $ that would have been held for no reason', (select round(amount, 2) from false_exceptions), null
order by 1;
