-- Reconciliation check: does any request have more than one record downstream?
-- Prevention inside (idempotency key + unique constraint in the mock ERP), detection at the edges:
-- systems beyond the ERP (a supplier over EDI, a bank) may not honor the key, so we also look for doubles
-- after the fact, by following the request number onto every downstream record.
-- Expected result: zero rows. Any row is a possible duplicate order to stop before payment.

with erp_records as (
    select request_id, count(*) as erp_records, string_agg(erp_number, ', ' order by erp_number) as erp_numbers
    from erp_requisitions
    group by request_id
),
purchase_orders_per_request as (
    select e.request_id, count(*) as purchase_orders
    from purchase_orders p
    join erp_requisitions e on e.erp_req_id = p.erp_req_id
    group by e.request_id
),
invoices_per_request as (
    select e.request_id, count(distinct i.invoice_id) as invoices
    from invoices i
    join purchase_orders p  on p.po_id = i.po_id
    join erp_requisitions e on e.erp_req_id = p.erp_req_id
    group by e.request_id
)
select r.request_id,
       coalesce(e.erp_records, 0)      as erp_records,
       e.erp_numbers,
       coalesce(p.purchase_orders, 0)  as purchase_orders,
       coalesce(i.invoices, 0)         as invoices
from requests r
left join erp_records e                  on e.request_id = r.request_id
left join purchase_orders_per_request p  on p.request_id = r.request_id
left join invoices_per_request i         on i.request_id = r.request_id
where coalesce(e.erp_records, 0) > 1
   or coalesce(p.purchase_orders, 0) > 1
   or coalesce(i.invoices, 0) > 1
order by r.request_id;
