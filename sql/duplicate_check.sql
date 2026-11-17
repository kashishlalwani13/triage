-- Possible-duplicate check for new requests.
-- The idempotency key stops the SAME submission being saved twice (a retry or a double-fire).
-- This catches a DIFFERENT submission for the same thing: the same unit already has an open request for the
-- same item, unit of measure and request type from the last few minutes (duplicates.window_min in the rule book).
-- The page shows a warning and asks the nurse to confirm. It warns, it doesn't block: the nurse may need more.
-- Requires sql/escalation.sql (for is_open). Safe to re-run.

create or replace function find_duplicate_request(p_unit_id bigint, p_item_id bigint, p_uom text, p_request_type text)
returns table (request_id bigint, quantity integer, status text, minutes_ago integer)
language sql stable as $$
    select r.request_id, r.quantity, r.status,
           floor(extract(epoch from now() - r.submitted_at) / 60)::integer
    from requests r
    where r.unit_id = p_unit_id
      and r.item_id = p_item_id
      and r.uom = p_uom
      and r.request_type = p_request_type
      and is_open(r.status)
      -- Real minutes, not the simulation clock: this is about people resubmitting, not about targets.
      and r.submitted_at > now() - make_interval(mins => setting('duplicates.window_min')::integer)
    order by r.submitted_at desc
    limit 1
$$;

-- The app connects as the owner; keep the public API locked out of this new function too (see sql/security.sql).
revoke execute on function find_duplicate_request(bigint, bigint, text, text) from public, anon, authenticated;

-- Show what it finds for the most recent request (it should find that request itself).
select d.*
from (select unit_id, item_id, uom, request_type from requests order by request_id desc limit 1) last_request,
     find_duplicate_request(last_request.unit_id, last_request.item_id, last_request.uom, last_request.request_type) d;
