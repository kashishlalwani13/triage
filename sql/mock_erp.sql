-- The mock ERP: a pretend ordering system that receives approved requests from Triage.
-- It is NOT a real ERP product. It exists to show how a safe integration behaves.
--
-- The integration worker calls it over Supabase's REST API:  POST /rest/v1/rpc/mock_erp_create_requisition
-- Requires: sql/schema.sql, sql/request_rules.sql (the setting() helper), settings synced. Safe to re-run.
--
-- It fails on purpose, in the two ways real integrations fail:
--   1. "Never arrived"  (mock_erp.fail_before_save_rate): error, nothing saved. A retry is simply needed.
--   2. "Reply lost"     (mock_erp.lost_reply_rate): the record IS saved, but the reply is slower than the
--      worker will wait, so the worker thinks it failed and retries. This is the case that causes duplicate
--      orders in real systems. Here the retry carries the same idempotency key, so it gets the existing record back.

-- ERP order numbers come from their own counter, like a real ERP's document numbering.
create sequence if not exists mock_erp_number_seq;

-- A non-stock requisition becomes a purchase order to the item's supplier, the way ERPs auto-create POs for
-- catalog items with a set supplier. Stock items get no PO: the storeroom picks them. The PO keeps the requisition's
-- id, so an invoice can be traced back to the nurse's request. PO-000120 belongs to REQ-000120.
create or replace function mock_erp_create_po(p_erp_req_id bigint) returns void
language plpgsql security definer set search_path = public as $$
declare
    v_po bigint;
begin
    insert into purchase_orders (po_number, supplier_id, erp_req_id)
    select 'PO-' || substr(e.erp_number, 5), coalesce(i.default_supplier_id, (select min(supplier_id) from suppliers)),
           e.erp_req_id
    from erp_requisitions e join items i on i.item_id = e.item_id
    where e.erp_req_id = p_erp_req_id and i.item_type = 'NON_STOCK'
    on conflict (po_number) do nothing
    returning po_id into v_po;

    if v_po is not null then   -- price per ordered unit = price per each x eaches in that unit
        insert into po_lines (po_id, line_number, item_id, quantity, uom, unit_price)
        select v_po, 1, e.item_id, e.quantity, e.uom, round(coalesce(i.unit_price, 0) * c.base_units_per_uom, 4)
        from erp_requisitions e
        join items i on i.item_id = e.item_id
        join uom_conversions c on c.item_id = e.item_id and c.uom = e.uom
        where e.erp_req_id = p_erp_req_id;
    end if;
end $$;
revoke execute on function mock_erp_create_po(bigint) from public, anon, authenticated;

create or replace function mock_erp_create_requisition(
    p_idempotency_key uuid,
    p_request_id      bigint,
    p_item_id         bigint,
    p_quantity        integer,
    p_uom             text,
    p_simulate        text default null   -- tests only: 'FAIL', 'LOST' or 'OK' instead of rolling the dice
)
returns json
language plpgsql
security definer          -- runs with the owner's rights, so the API caller needs permission for this function only
set search_path = public  -- standard safety setting for security definer functions
as $$
declare
    dice        double precision := random();
    fail_rate   numeric := setting('mock_erp.fail_before_save_rate')::numeric;
    lost_rate   numeric := setting('mock_erp.lost_reply_rate')::numeric;
    outcome     text;
    existing    erp_requisitions%rowtype;
    new_number  text;
begin
    -- Decide this call's fate: fail, answer slowly, or answer normally.
    outcome := coalesce(p_simulate,
                        case when dice < fail_rate             then 'FAIL'
                             when dice < fail_rate + lost_rate then 'LOST'
                             else 'OK' end);

    -- 1. "Never arrived": refuse before saving anything. PT503 makes the web API answer HTTP 503 (service unavailable).
    if outcome = 'FAIL' then
        raise exception 'Mock ERP unavailable, nothing was saved' using errcode = 'PT503';
    end if;

    -- 2. The duplicate guard: have we seen this ticket number before? Then return that record, never a new one.
    select * into existing from erp_requisitions where idempotency_key = p_idempotency_key;

    if not found then
        new_number := 'REQ-' || lpad(nextval('mock_erp_number_seq')::text, 6, '0');
        -- "on conflict do nothing" covers two calls arriving at the same instant: the unique key lets only one in.
        insert into erp_requisitions (erp_number, idempotency_key, request_id, item_id, quantity, uom)
        values (new_number, p_idempotency_key, p_request_id, p_item_id, p_quantity, p_uom)
        on conflict (idempotency_key) do nothing;
        select * into existing from erp_requisitions where idempotency_key = p_idempotency_key;
        if existing.erp_number = new_number then   -- this call created the record, so create its PO (once)
            perform mock_erp_create_po(existing.erp_req_id);
        end if;
    end if;

    -- 3. "Reply lost": the record is saved, but we answer later than the worker is willing to wait.
    if outcome = 'LOST' then
        perform pg_sleep(setting('mock_erp.slow_reply_sec')::numeric);
    end if;

    return json_build_object(
        'erp_number',      existing.erp_number,
        'already_existed', existing.erp_number is distinct from new_number   -- true = this key was seen before
    );
end;
$$;

-- Open exactly one door: only the server-side key (service_role) may call this function. Never the public key.
revoke execute on function mock_erp_create_requisition(uuid, bigint, bigint, integer, text, text) from public, anon, authenticated;
grant  execute on function mock_erp_create_requisition(uuid, bigint, bigint, integer, text, text) to service_role;

-- Backfill: give earlier non-stock requisitions their PO too. Safe to re-run (one PO per requisition).
select mock_erp_create_po(erp_req_id)
from erp_requisitions e
where not exists (select 1 from purchase_orders p where p.erp_req_id = e.erp_req_id);

-- Tell the web API to notice the new function.
notify pgrst, 'reload schema';

-- Confirm who can call it: only service_role should say true.
select r.rolname as role,
       has_function_privilege(r.rolname, 'mock_erp_create_requisition(uuid, bigint, bigint, integer, text, text)', 'execute') as can_call
from pg_roles r
where r.rolname in ('anon', 'authenticated', 'service_role')
order by r.rolname;
