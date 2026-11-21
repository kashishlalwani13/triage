-- Accounts payable: who may do what to a match exception, the function that does it, and what the AP page shows.
-- Same pattern as sql/request_actions.sql: the page shows only allowed buttons, and the function checks again.
-- Requires sql/three_way_match.sql. Safe to re-run.

-- The rule list. One row = "this role may do this action to an exception in this status".
create or replace view exception_rules as
select * from (values
    ('APPROVE', 'AP_CLERK', 'OPEN', 'APPROVED'),   -- pay anyway (a reason is required)
    ('APPROVE', 'AP_CLERK', 'HELD', 'APPROVED'),
    ('HOLD',    'AP_CLERK', 'OPEN', 'HELD'),       -- wait, e.g. for the supplier's credit note or the dock's count
    ('REJECT',  'AP_CLERK', 'OPEN', 'REJECTED'),   -- don't pay, send back to the supplier
    ('REJECT',  'AP_CLERK', 'HELD', 'REJECTED')
) as rules (action, role, from_status, to_status);


create or replace function allowed_exception_actions(p_exception_id bigint, p_role text)
returns table (action text, to_status text)
language sql stable as $$
    select r.action, r.to_status
    from exceptions e
    join exception_rules r on r.role = p_role and r.from_status = e.status
    where e.exception_id = p_exception_id
$$;


-- Do one action: check it's allowed, change the status, write the history. Returns the new status.
create or replace function act_on_exception(p_exception_id bigint, p_action text, p_role text, p_note text default null)
returns text
language plpgsql as $$
declare
    old_status text;
    new_status text;
begin
    -- Lock the row, so two clerks clicking at once can't both act on it.
    select status into old_status from exceptions where exception_id = p_exception_id for update;
    if old_status is null then
        raise exception 'Exception % does not exist', p_exception_id;
    end if;

    select a.to_status into new_status from allowed_exception_actions(p_exception_id, p_role) a where a.action = p_action;
    if new_status is null then
        raise exception '% can''t % exception % while it is %', p_role, lower(p_action), p_exception_id, old_status;
    end if;

    -- Paying an invoice that failed matching is the riskiest AP decision, so it must say why.
    if p_action = 'APPROVE' and coalesce(trim(p_note), '') = '' then
        raise exception 'Approving an exception needs a reason';
    end if;

    update exceptions set status = new_status where exception_id = p_exception_id;
    insert into exception_actions (exception_id, action, actor_role, note) values (p_exception_id, p_action, p_role, p_note);
    return new_status;
end $$;


-- One row per exception, with the documents side by side and a plain-English explanation.
create or replace view exception_details as
select e.exception_id, e.status, e.reason_code, e.amount_on_hold, e.created_at,
       inv.invoice_number, s.supplier_name, po.po_number, i.brand_name, i.category,
       il.quantity || ' ' || il.uom || ' at $' || round(il.unit_price, 2)   as billed,
       pl.quantity || ' ' || pl.uom || ' at $' || round(pl.unit_price, 2)   as ordered,
       coalesce((select string_agg(rl.quantity || ' ' || rl.uom, ' + ') from receipt_lines rl
                 where rl.po_line_id = pl.po_line_id), 'nothing yet')         as received,
       case e.reason_code
           when 'DUP_INVOICE'       then 'Invoice ' || inv.invoice_number || ' from this supplier was already received. Paying it would pay twice.'
           when 'NO_RECEIPT'        then 'Billed before the dock recorded any delivery for this PO line.'
           when 'UOM_NO_CONVERSION' then 'Billed in ' || il.uom || ', a unit with no conversion for this item, so it can''t be compared with the PO.'
           when 'QTY_OVER_RECEIPT'  then 'This invoice bills ' || round(m.invoiced_base_qty) || ' each. With any earlier invoices on this PO line, that is more than the '
                                         || round(m.received_base_qty) || ' each received.'
           when 'PRICE_VAR'         then 'Price per each is $' || round(m.invoiced_base_price, 4) || ' vs $' || round(m.po_base_price, 4)
                                         || ' on the PO (' || round(100 * (m.invoiced_base_price / m.po_base_price - 1), 1)
                                         || '%; the tolerance is ' || round(100 * setting('matching.price_tolerance_share')::numeric) || '%).'
       end as explanation,
       (select a.note from exception_actions a where a.exception_id = e.exception_id
        order by a.action_id desc limit 1)                                      as last_note
from exceptions e
join match_results m  on m.match_id = e.match_id
join invoice_lines il on il.invoice_line_id = m.invoice_line_id
join invoices inv     on inv.invoice_id = il.invoice_id
join suppliers s      on s.supplier_id = inv.supplier_id
join po_lines pl      on pl.po_line_id = il.po_line_id
join purchase_orders po on po.po_id = pl.po_id
join items i          on i.item_id = il.item_id;


-- Invoices that matched only because units were converted: what the old way would have held.
create or replace view converted_matches as
select inv.invoice_number, s.supplier_name, po.po_number, i.brand_name,
       il.quantity || ' ' || il.uom || ' at $' || round(il.unit_price, 4) as billed,
       pl.quantity || ' ' || pl.uom || ' at $' || round(pl.unit_price, 2) as ordered,
       round(m.invoiced_base_qty) as base_units,
       round(il.quantity * il.unit_price, 2) as amount
from match_results m
join invoice_lines il on il.invoice_line_id = m.invoice_line_id
join invoices inv     on inv.invoice_id = il.invoice_id
join suppliers s      on s.supplier_id = inv.supplier_id
join po_lines pl      on pl.po_line_id = il.po_line_id
join purchase_orders po on po.po_id = pl.po_id
join items i          on i.item_id = il.item_id
where m.normalized and m.reason_code = 'UOM_CONVERTED';


revoke all on exception_rules, exception_details, converted_matches from anon, authenticated;
revoke execute on function allowed_exception_actions(bigint, text), act_on_exception(bigint, text, text, text)
    from public, anon, authenticated;

-- Show a few explanations, so the run confirms the view works.
select exception_id, reason_code, billed, ordered, received, explanation
from exception_details order by reason_code, exception_id limit 7;
