-- Three-way match: compare each invoice line with its purchase order line and what the dock received.
-- Requires sql/schema.sql, sql/request_rules.sql (the setting() helper) and settings synced. Safe to re-run.
--
-- With normalization (p_normalized = true): PO, receipt and invoice are converted to base units (eaches) first,
-- using uom_conversions (built from real FDA GUDID packaging). "1 BX at $50" and "100 EA at $0.50" then match.
-- Without normalization (false): a matcher that can only compare like with like. An invoice in a different unit
-- than the PO can't be compared, so it becomes an exception. Running both shows the false exceptions avoided.
--
-- Checks, in order. The first that applies sets the reason code:
--   DUP_INVOICE        the same supplier sent this invoice number before (an earlier invoice)
--   NO_RECEIPT         nothing has been received against the PO line
--   UOM_NO_CONVERSION  a unit can't be converted to base units (without normalization: any unit different from the PO)
--   QTY_OVER_RECEIPT   this line plus everything billed earlier on the same PO line is more base units than were
--                      received. Cumulative, so the same goods billed again under a NEW invoice number are caught
--                      (a supplier system that doesn't honor our duplicate check can't get paid twice).
--   PRICE_VAR          price per base unit differs from the PO by more than matching.price_tolerance_share (2%)
--   UOM_CONVERTED      matched, but only after converting units: NOT an exception
--   MATCHED            matched, same units

-- p_invoice_line_id: match just that line (used by the triggers below); null = every line.
drop function if exists run_three_way_match(boolean);   -- older one-argument version
create or replace function run_three_way_match(p_normalized boolean, p_invoice_line_id bigint default null)
returns integer
language plpgsql as $$
declare
    tolerance  numeric := setting('matching.price_tolerance_share')::numeric;
    line_count integer;
begin
    with lines as (
        select il.invoice_line_id, il.item_id, il.quantity as inv_qty, il.uom as inv_uom, il.unit_price as inv_price,
               inv.invoice_id, inv.supplier_id, inv.invoice_number,
               pl.po_line_id, pl.quantity as po_qty, pl.uom as po_uom, pl.unit_price as po_price
        from invoice_lines il
        join invoices inv on inv.invoice_id = il.invoice_id
        join po_lines pl  on pl.po_line_id = il.po_line_id
    ),
    -- How many base units one unit is worth. Without normalization only "same unit as the PO" is comparable (1),
    -- anything else is null, meaning "can't compare".
    factors as (
        select l.*,
               case when p_normalized then (select base_units_per_uom from uom_conversions c
                                            where c.item_id = l.item_id and c.uom = l.inv_uom)
                    when l.inv_uom = l.po_uom then 1 end as inv_factor,
               case when p_normalized then (select base_units_per_uom from uom_conversions c
                                            where c.item_id = l.item_id and c.uom = l.po_uom)
                    else 1 end as po_factor
        from lines l
    ),
    -- Everything received against the PO line, converted the same way. null = nothing received.
    received as (
        select f.invoice_line_id,
               sum(rl.quantity * case when p_normalized then (select base_units_per_uom from uom_conversions c
                                                              where c.item_id = f.item_id and c.uom = rl.uom)
                                      when rl.uom = f.po_uom then 1 end) as received_base_qty,
               count(rl.receipt_line_id) as receipt_lines
        from factors f
        left join receipt_lines rl on rl.po_line_id = f.po_line_id
        group by f.invoice_line_id
    ),
    compared as (
        select f.invoice_line_id, f.inv_uom, f.po_uom,
               f.po_qty * f.po_factor                    as po_base_qty,
               r.received_base_qty,
               f.inv_qty * f.inv_factor                  as invoiced_base_qty,
               f.po_price / f.po_factor                  as po_base_price,
               f.inv_price / f.inv_factor                as invoiced_base_price,
               f.inv_qty * f.inv_price                   as line_amount,
               r.receipt_lines,
               -- Base units already billed on this PO line by earlier invoices (exact duplicates left out: they are
               -- flagged DUP_INVOICE on their own).
               (select coalesce(sum(e.inv_qty * e.inv_factor), 0) from factors e
                where e.po_line_id = f.po_line_id and e.invoice_id < f.invoice_id
                  and not exists (select 1 from invoices d
                                  where d.supplier_id = e.supplier_id and d.invoice_number = e.invoice_number
                                    and d.invoice_id < e.invoice_id)) as billed_before_base_qty,
               exists (select 1 from invoices earlier
                       where earlier.supplier_id = f.supplier_id
                         and earlier.invoice_number = f.invoice_number
                         and earlier.invoice_id < f.invoice_id) as seen_before
        from factors f
        join received r using (invoice_line_id)
        where p_invoice_line_id is null or f.invoice_line_id = p_invoice_line_id
    ),
    decided as (
        select c.*,
               case when seen_before                                   then 'DUP_INVOICE'
                    when receipt_lines = 0                             then 'NO_RECEIPT'
                    when invoiced_base_qty is null or po_base_price is null
                         or received_base_qty is null                  then 'UOM_NO_CONVERSION'
                    when invoiced_base_qty + billed_before_base_qty > received_base_qty
                                                                       then 'QTY_OVER_RECEIPT'
                    when abs(invoiced_base_price - po_base_price) > po_base_price * tolerance
                                                                       then 'PRICE_VAR'
                    when inv_uom <> po_uom                             then 'UOM_CONVERTED'
                    else 'MATCHED' end as reason_code
        from compared c
    ),
    saved as (
        insert into match_results (invoice_line_id, normalized, po_base_qty, received_base_qty, invoiced_base_qty,
                                   po_base_price, invoiced_base_price, reason_code, is_exception, matched_at)
        select invoice_line_id, p_normalized, po_base_qty, received_base_qty, invoiced_base_qty,
               po_base_price, invoiced_base_price, reason_code,
               reason_code not in ('MATCHED', 'UOM_CONVERTED'), now()
        from decided
        on conflict (invoice_line_id, normalized) do update set
            po_base_qty = excluded.po_base_qty, received_base_qty = excluded.received_base_qty,
            invoiced_base_qty = excluded.invoiced_base_qty, po_base_price = excluded.po_base_price,
            invoiced_base_price = excluded.invoiced_base_price, reason_code = excluded.reason_code,
            is_exception = excluded.is_exception, matched_at = excluded.matched_at
        returning match_id, is_exception
    )
    select count(*) into line_count from saved;

    -- Only the real (normalized) run creates or clears work for the AP Clerk. The other run is only for comparison.
    if p_normalized then
        -- New exceptions go to the AP queue. An exception still waiting (OPEN or HELD) takes the latest reason,
        -- e.g. NO_RECEIPT becomes QTY_OVER_RECEIPT once a short delivery arrives.
        insert into exceptions (match_id, reason_code, amount_on_hold)
        select m.match_id, m.reason_code, round(il.quantity * il.unit_price, 2)
        from match_results m
        join invoice_lines il using (invoice_line_id)
        where m.normalized and m.is_exception
          and (p_invoice_line_id is null or m.invoice_line_id = p_invoice_line_id)
        on conflict (match_id) do update set reason_code = excluded.reason_code
        where exceptions.status in ('OPEN', 'HELD');

        -- Waiting exceptions that now match (e.g. the missing receipt arrived) are released automatically,
        -- with a SYSTEM entry in the audit trail.
        with released as (
            update exceptions e set status = 'APPROVED'
            from match_results m
            where m.match_id = e.match_id and m.normalized and not m.is_exception
              and e.status in ('OPEN', 'HELD')
              and (p_invoice_line_id is null or m.invoice_line_id = p_invoice_line_id)
            returning e.exception_id, m.reason_code
        )
        insert into exception_actions (exception_id, action, actor_role, note)
        select exception_id, 'APPROVE', 'SYSTEM', 'Released automatically: now matches (' || reason_code || ')'
        from released;
    end if;

    return line_count;
end;
$$;

revoke execute on function run_three_way_match(boolean, bigint) from public, anon, authenticated;


-- Match automatically, the way an AP system does: every new invoice line is matched the moment it arrives...
create or replace function match_new_invoice_line() returns trigger
language plpgsql as $$
begin
    perform run_three_way_match(true,  new.invoice_line_id);
    perform run_three_way_match(false, new.invoice_line_id);
    return null;
end $$;

drop trigger if exists match_on_invoice_line on invoice_lines;
create trigger match_on_invoice_line after insert on invoice_lines
for each row execute function match_new_invoice_line();

-- ...and when goods arrive, every invoice line on that PO line is matched again, so an invoice waiting for its
-- receipt is released (or its reason updated) without anyone pressing a button.
create or replace function rematch_after_receipt() returns trigger
language plpgsql as $$
declare
    line record;
begin
    for line in select invoice_line_id from invoice_lines where po_line_id = new.po_line_id order by invoice_line_id loop
        perform run_three_way_match(true,  line.invoice_line_id);
        perform run_three_way_match(false, line.invoice_line_id);
    end loop;
    return null;
end $$;

drop trigger if exists rematch_on_receipt_line on receipt_lines;
create trigger rematch_on_receipt_line after insert on receipt_lines
for each row execute function rematch_after_receipt();

revoke execute on function match_new_invoice_line(), rematch_after_receipt() from public, anon, authenticated;

-- Run both ways and compare.
select run_three_way_match(true)  as lines_matched_with_conversion,
       run_three_way_match(false) as lines_matched_without_conversion;
