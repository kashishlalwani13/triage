-- Test the three-way match (sql/three_way_match.sql) with expected vs actual, with and without unit conversion.
-- Nothing here calls the matcher directly: every line is matched by the triggers as documents arrive.
-- Builds nine hand-made cases on one real item that comes in boxes (PO numbers 'TEST-PO-'), runs the matcher,
-- records the answers, then deletes the test documents so the AP Clerk never sees them. Safe to re-run.

-- Remove test documents (children first, because of foreign keys).
create or replace function pg_temp.delete_test_documents() returns void language sql as $$
    delete from exception_actions where exception_id in (select exception_id from exceptions where match_id in
        (select match_id from match_results where invoice_line_id in (select invoice_line_id from invoice_lines
            where invoice_id in (select invoice_id from invoices where invoice_number like 'TEST-INV-%'))));
    delete from exceptions    where match_id in (select match_id from match_results where invoice_line_id in
        (select invoice_line_id from invoice_lines where invoice_id in
            (select invoice_id from invoices where invoice_number like 'TEST-INV-%')));
    delete from match_results where invoice_line_id in (select invoice_line_id from invoice_lines where invoice_id in
            (select invoice_id from invoices where invoice_number like 'TEST-INV-%'));
    delete from invoice_lines where invoice_id in (select invoice_id from invoices where invoice_number like 'TEST-INV-%');
    delete from invoices      where invoice_number like 'TEST-INV-%';
    delete from receipt_lines where receipt_id in (select receipt_id from receipts where po_id in
            (select po_id from purchase_orders where po_number like 'TEST-PO-%'));
    delete from receipts      where po_id in (select po_id from purchase_orders where po_number like 'TEST-PO-%');
    delete from po_lines      where po_id in (select po_id from purchase_orders where po_number like 'TEST-PO-%');
    delete from purchase_orders where po_number like 'TEST-PO-%';
$$;
select pg_temp.delete_test_documents();

-- The test item: the first item that comes in boxes. Every PO orders 2 boxes at $0.50 per each.
create temp table test_item as
select item_id, base_units_per_uom as per_box, 0.50 * base_units_per_uom as box_price,
       (select min(supplier_id) from suppliers) as supplier_id
from uom_conversions where uom = 'BX' order by item_id limit 1;

-- One case = one PO line (2 BX), an optional receipt, and an invoice (sent twice if p_dup). Returns the invoice line.
create or replace function pg_temp.make_case(p_step int, p_rec_qty int, p_rec_uom text,
                                             p_inv_qty numeric, p_inv_uom text, p_inv_price numeric,
                                             p_dup boolean default false) returns bigint
language plpgsql as $$
declare
    t test_item%rowtype;
    v_po bigint; v_line bigint; v_receipt bigint; v_invoice bigint; v_inv_line bigint;
begin
    select * into t from test_item;
    insert into purchase_orders (po_number, supplier_id) values ('TEST-PO-' || p_step, t.supplier_id) returning po_id into v_po;
    insert into po_lines (po_id, line_number, item_id, quantity, uom, unit_price)
    values (v_po, 1, t.item_id, 2, 'BX', t.box_price) returning po_line_id into v_line;
    if p_rec_qty is not null then
        insert into receipts (po_id) values (v_po) returning receipt_id into v_receipt;
        insert into receipt_lines (receipt_id, po_line_id, quantity, uom) values (v_receipt, v_line, p_rec_qty, p_rec_uom);
    end if;
    for i in 1 .. case when p_dup then 2 else 1 end loop
        insert into invoices (supplier_id, invoice_number, po_id) values (t.supplier_id, 'TEST-INV-' || p_step, v_po)
        returning invoice_id into v_invoice;
        insert into invoice_lines (invoice_id, po_line_id, item_id, quantity, uom, unit_price)
        values (v_invoice, v_line, t.item_id, p_inv_qty, p_inv_uom, p_inv_price) returning invoice_line_id into v_inv_line;
    end loop;
    return v_inv_line;   -- for a duplicate, the second copy
end;
$$;

create temp table cases (step int, what text, invoice_line_id bigint, expected_with text, expected_without text);
insert into cases
select 1, 'Billed exactly as ordered (2 BX)',            pg_temp.make_case(1, 2, 'BX', 2, 'BX', box_price),                 'MATCHED', 'MATCHED' from test_item
union all select 2, 'Billed in eaches: same goods, same money', pg_temp.make_case(2, 2, 'BX', 2 * per_box, 'EA', 0.50), 'UOM_CONVERTED', 'UOM_NO_CONVERSION' from test_item
union all select 3, 'Price 5% over the PO',                   pg_temp.make_case(3, 2, 'BX', 2, 'BX', box_price * 1.05),         'PRICE_VAR', 'PRICE_VAR' from test_item
union all select 4, 'Price 1% over (within the 2% tolerance)', pg_temp.make_case(4, 2, 'BX', 2, 'BX', box_price * 1.01),         'MATCHED', 'MATCHED' from test_item
union all select 5, 'Billed 2 BX, dock received 1 BX',        pg_temp.make_case(5, 1, 'BX', 2, 'BX', box_price),                 'QTY_OVER_RECEIPT', 'QTY_OVER_RECEIPT' from test_item
union all select 6, 'Billed before anything was received',    pg_temp.make_case(6, null, null, 2, 'BX', box_price),             'NO_RECEIPT', 'NO_RECEIPT' from test_item
union all select 7, 'Same invoice number sent twice',         pg_temp.make_case(7, 2, 'BX', 2, 'BX', box_price, true),           'DUP_INVOICE', 'DUP_INVOICE' from test_item
union all select 8, 'Billed in DZ, a unit with no conversion', pg_temp.make_case(8, 2, 'BX', 2, 'DZ', box_price),                'UOM_NO_CONVERSION', 'UOM_NO_CONVERSION' from test_item
union all select 9, 'Dock counted in eaches, billed in boxes', pg_temp.make_case(9, (2 * per_box)::int, 'EA', 2, 'BX', box_price), 'MATCHED', 'UOM_NO_CONVERSION' from test_item;

-- 10: the same goods billed again under a NEW invoice number (a supplier system that ignores our duplicate check).
-- Copies case 1's invoice with a different number; the cumulative check must catch it.
insert into invoices (supplier_id, invoice_number, po_id)
select supplier_id, 'TEST-INV-10', po_id from invoices where invoice_number = 'TEST-INV-1';
insert into invoice_lines (invoice_id, po_line_id, item_id, quantity, uom, unit_price)
select (select invoice_id from invoices where invoice_number = 'TEST-INV-10'), po_line_id, item_id, quantity, uom, unit_price
from invoice_lines where invoice_id = (select invoice_id from invoices where invoice_number = 'TEST-INV-1');
insert into cases
select 10, 'Same goods billed again, new invoice number',
       (select invoice_line_id from invoice_lines where invoice_id = (select invoice_id from invoices where invoice_number = 'TEST-INV-10')),
       'QTY_OVER_RECEIPT', 'QTY_OVER_RECEIPT';

-- 11-12: matched automatically on arrival, then released automatically when the goods arrive.
-- The invoice comes first (no receipt yet), so the trigger files a NO_RECEIPT exception; then the dock receives
-- the 2 BX, the receipt trigger re-matches the line, and the exception is approved by SYSTEM.
insert into cases
select 11, 'Invoice before goods, then the goods arrive', pg_temp.make_case(11, null, null, 2, 'BX', box_price),
       'MATCHED', 'MATCHED' from test_item;
create temp table held_before as      -- what the trigger decided before the goods arrived
select e.status, e.reason_code from exceptions e join match_results m using (match_id)
where m.invoice_line_id = (select invoice_line_id from cases where step = 11) and m.normalized;
insert into receipts (po_id) select po_id from purchase_orders where po_number = 'TEST-PO-11';
insert into receipt_lines (receipt_id, po_line_id, quantity, uom)
select r.receipt_id, pl.po_line_id, 2, 'BX'
from receipts r join purchase_orders po using (po_id) join po_lines pl on pl.po_id = po.po_id
where po.po_number = 'TEST-PO-11';

-- No manual match run: everything above was matched by the triggers alone.

-- Record the answers before the test documents are deleted.
create temp table results as
select c.step, c.what, c.expected_with,
       (select reason_code from match_results m where m.invoice_line_id = c.invoice_line_id and m.normalized)     as actual_with,
       c.expected_without,
       (select reason_code from match_results m where m.invoice_line_id = c.invoice_line_id and not m.normalized) as actual_without
from cases c;

insert into results
select 12, 'Held as no receipt, then released by SYSTEM',
       'HELD: NO_RECEIPT', (select 'HELD: ' || reason_code from held_before where status = 'OPEN'),
       'APPROVED by SYSTEM',
       (select e.status || ' by ' || a.actor_role
        from exceptions e join match_results m using (match_id) join exception_actions a using (exception_id)
        where m.invoice_line_id = (select invoice_line_id from cases where step = 11) and m.normalized
        order by a.action_id desc limit 1);

select pg_temp.delete_test_documents();

select step, what, expected_with, actual_with, expected_without, actual_without,
       case when expected_with = actual_with and expected_without = actual_without then 'Pass' else 'FAIL' end as result
from results order by step;
