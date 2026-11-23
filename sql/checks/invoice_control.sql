-- Invoice control in one row: matching volume, exception rate, money on hold, and what unit conversion avoided.
-- The dashboard's "Invoice control" tiles come from this query.

with false_exceptions as (
    select count(*) as lines, coalesce(sum(il.quantity * il.unit_price), 0) as amount
    from match_results raw
    join match_results conv on conv.invoice_line_id = raw.invoice_line_id and conv.normalized
    join invoice_lines il   on il.invoice_line_id = raw.invoice_line_id
    where not raw.normalized and raw.is_exception and not conv.is_exception
)
select (select count(*) from match_results where normalized)                                    as invoice_lines,
       (select count(*) from match_results where normalized and not is_exception)               as paid_without_a_touch,
       (select count(*) from match_results where normalized and is_exception)                   as exceptions,
       (select round(100.0 * count(*) filter (where is_exception) / nullif(count(*), 0), 1)
        from match_results where normalized)                                                    as exception_rate_pct,
       (select count(*) from match_results where not normalized and is_exception)               as exceptions_without_conversion,
       (select lines from false_exceptions)                                                     as false_exceptions_avoided,
       (select round(amount, 2) from false_exceptions)                                          as dollars_not_held_for_no_reason,
       (select coalesce(sum(amount_on_hold), 0) from exceptions where status in ('OPEN', 'HELD')) as dollars_on_hold,
       (select count(*) from exception_actions where actor_role = 'SYSTEM')                      as released_automatically;
