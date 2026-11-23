-- Test the AP Clerk rules (sql/ap_actions.sql) with expected vs actual.
-- Creates one invoice 5% over its PO price (PO 'TEST-AP-PO'), so the matcher's trigger files a PRICE_VAR exception,
-- then walks it through the rules. Deletes its documents at the end. Safe to re-run.

create or replace function pg_temp.delete_ap_test() returns void language sql as $$
    delete from exception_actions where exception_id in (select exception_id from exceptions where match_id in
        (select match_id from match_results where invoice_line_id in (select invoice_line_id from invoice_lines
            where invoice_id in (select invoice_id from invoices where invoice_number = 'TEST-AP-INV'))));
    delete from exceptions where match_id in (select match_id from match_results where invoice_line_id in
        (select invoice_line_id from invoice_lines where invoice_id in
            (select invoice_id from invoices where invoice_number = 'TEST-AP-INV')));
    delete from match_results where invoice_line_id in (select invoice_line_id from invoice_lines where invoice_id in
        (select invoice_id from invoices where invoice_number = 'TEST-AP-INV'));
    delete from invoice_lines where invoice_id in (select invoice_id from invoices where invoice_number = 'TEST-AP-INV');
    delete from invoices where invoice_number = 'TEST-AP-INV';
    delete from receipt_lines where receipt_id in (select receipt_id from receipts where po_id in
        (select po_id from purchase_orders where po_number = 'TEST-AP-PO'));
    delete from receipts where po_id in (select po_id from purchase_orders where po_number = 'TEST-AP-PO');
    delete from po_lines where po_id in (select po_id from purchase_orders where po_number = 'TEST-AP-PO');
    delete from purchase_orders where po_number = 'TEST-AP-PO';
$$;
select pg_temp.delete_ap_test();

-- The documents: 2 BX ordered at $50, 2 BX received, billed at $52.50 (5% over: beyond the 2% tolerance).
do $$
declare
    v_item bigint := (select item_id from uom_conversions where uom = 'BX' order by item_id limit 1);
    v_supplier bigint := (select min(supplier_id) from suppliers);
    v_po bigint; v_line bigint; v_receipt bigint; v_invoice bigint;
begin
    insert into purchase_orders (po_number, supplier_id) values ('TEST-AP-PO', v_supplier) returning po_id into v_po;
    insert into po_lines (po_id, line_number, item_id, quantity, uom, unit_price)
    values (v_po, 1, v_item, 2, 'BX', 50) returning po_line_id into v_line;
    insert into receipts (po_id) values (v_po) returning receipt_id into v_receipt;
    insert into receipt_lines (receipt_id, po_line_id, quantity, uom) values (v_receipt, v_line, 2, 'BX');
    insert into invoices (supplier_id, invoice_number, po_id) values (v_supplier, 'TEST-AP-INV', v_po)
    returning invoice_id into v_invoice;
    insert into invoice_lines (invoice_id, po_line_id, item_id, quantity, uom, unit_price)
    values (v_invoice, v_line, v_item, 2, 'BX', 52.50);   -- the trigger matches it and files the exception
end $$;

create temp table results (step integer, what text, expected text, actual text);

do $$
declare
    x bigint := (select e.exception_id from exceptions e join match_results m using (match_id)
                 join invoice_lines il using (invoice_line_id) join invoices i using (invoice_id)
                 where i.invoice_number = 'TEST-AP-INV' and m.normalized);
    outcome text;
begin
    insert into results values (1, 'Exception filed by the matcher', 'OPEN: PRICE_VAR',
        (select status || ': ' || reason_code from exceptions where exception_id = x));

    insert into results values (2, 'Buttons the AP Clerk sees', 'APPROVE,HOLD,REJECT',
        (select string_agg(action, ',' order by action) from allowed_exception_actions(x, 'AP_CLERK')));
    insert into results values (3, 'Buttons a Nurse sees', 'none',
        coalesce((select string_agg(action, ',') from allowed_exception_actions(x, 'NURSE')), 'none'));

    begin   -- a Nurse calling the function directly, bypassing the screen
        perform act_on_exception(x, 'APPROVE', 'NURSE', 'looks fine');
        outcome := 'allowed';
    exception when others then outcome := 'refused';
    end;
    insert into results values (4, 'Nurse tries to approve', 'refused', outcome);

    begin
        perform act_on_exception(x, 'APPROVE', 'AP_CLERK', '  ');
        outcome := 'allowed';
    exception when others then outcome := 'refused';
    end;
    insert into results values (5, 'AP Clerk approves without a reason', 'refused', outcome);

    insert into results values (6, 'AP Clerk holds it', 'HELD', act_on_exception(x, 'HOLD', 'AP_CLERK', 'Asked supplier'));
    insert into results values (7, 'Buttons on a held exception', 'APPROVE,REJECT',
        (select string_agg(action, ',' order by action) from allowed_exception_actions(x, 'AP_CLERK')));
    insert into results values (8, 'AP Clerk approves with a reason', 'APPROVED',
        act_on_exception(x, 'APPROVE', 'AP_CLERK', 'Price increase confirmed by Buyer'));
    insert into results values (9, 'Buttons after approval', 'none',
        coalesce((select string_agg(action, ',') from allowed_exception_actions(x, 'AP_CLERK')), 'none'));
    insert into results values (10, 'Audit trail', 'HOLD by AP_CLERK, APPROVE by AP_CLERK',
        (select string_agg(action || ' by ' || actor_role, ', ' order by action_id)
         from exception_actions where exception_id = x));
end $$;

select pg_temp.delete_ap_test();

select step, what, expected, actual, case when expected = actual then 'Pass' else 'FAIL' end as result
from results order by step;
