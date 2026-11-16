-- The triage desk: rules that run automatically on every new request, whoever enters it
-- (nurse page, call-center agent or simulator). Nobody can skip them, because they live in the database.
--
-- On every new request:
--   1. Route it:   stock item -> STOCK_REQUEST (Dispatch picks it), non-stock -> REQUISITION (ordered from a supplier).
--   2. Approval:   only REGULAR requests over the limit wait for a Buyer. STAT and Emergency skip it;
--                  a Buyer reviews them afterward.
--   3. STAT pages: in business hours page Dispatch (level 1); after hours page the On-Call Admin directly (level 3).
--   4. History:    every decision is written to request_events, with the reason.
-- All limits and hours come from the settings table (copied from config/settings.yaml).
-- Safe to re-run: functions are replaced and triggers recreated.


-- Read one rule from the settings table.
-- Fails loudly if the rule is missing, so a typo can never silently turn a rule off.
create or replace function setting(setting_key text) returns text
language plpgsql stable as $$
declare
    setting_value text;
begin
    select value into setting_value from settings where key = setting_key;
    if setting_value is null then
        raise exception 'Missing setting "%". Run: python src/sync_settings.py', setting_key;
    end if;
    return setting_value;
end $$;


-- Is this moment inside business hours, in the hospital's local time?
create or replace function is_business_hours(moment timestamptz) returns boolean
language plpgsql stable as $$
declare
    local_time timestamp := moment at time zone setting('business_hours.time_zone');
    is_weekday boolean   := extract(isodow from local_time) <= 5;   -- Monday = 1 ... Sunday = 7
begin
    if setting('business_hours.weekdays_only')::boolean and not is_weekday then
        return false;
    end if;
    return local_time::time >= setting('business_hours.start')::time
       and local_time::time <  setting('business_hours.end')::time;
end $$;


-- Cost of a request in dollars: convert to eaches with the UOM chart, then multiply by the price per each.
-- Example: 2 CS of a syringe with CS = 800 EA at $0.25 each -> 2 x 800 x 0.25 = $400.
-- Returns null when the item has no conversion for that UOM.
create or replace function request_cost(p_item_id bigint, p_quantity integer, p_uom text) returns numeric
language sql stable as $$
    select p_quantity * c.base_units_per_uom * i.unit_price
    from items i
    join uom_conversions c on c.item_id = i.item_id and c.uom = p_uom
    where i.item_id = p_item_id
$$;


-- BEFORE the row is saved: decide route and status (rules 1 and 2).
create or replace function triage_request() returns trigger
language plpgsql as $$
declare
    item_kind text;
    cost      numeric := request_cost(new.item_id, new.quantity, new.uom);
begin
    if cost is null then
        raise exception 'Item % has no conversion for UOM "%". Pick a UOM from its conversion chart.', new.item_id, new.uom;
    end if;

    -- Rule 1: route by item type.
    select item_type into item_kind from items where item_id = new.item_id;
    new.route := case when item_kind = 'STOCK' then 'STOCK_REQUEST' else 'REQUISITION' end;

    -- Rule 2: only Regular requests over the limit need approval.
    if new.request_type = 'REGULAR' and cost > setting('approval.regular_limit_usd')::numeric then
        new.status := 'PENDING_APPROVAL';
    else
        new.status := 'APPROVED';
    end if;

    return new;
end $$;


-- AFTER the row is saved (so it has a request_id): write the history and send STAT pages (rules 3 and 4).
create or replace function log_new_request() returns trigger
language plpgsql as $$
declare
    cost        numeric := request_cost(new.item_id, new.quantity, new.uom);
    cost_text   text    := '$' || to_char(cost, 'FM999,999,990.00');
    limit_text  text    := '$' || to_char(setting('approval.regular_limit_usd')::numeric, 'FM999,999,990');
    after_hours boolean := not is_business_hours(new.submitted_at);
    reason      text;
begin
    -- Who submitted it. created_at = submitted_at keeps the timeline exact, even for simulated requests.
    insert into request_events (request_id, event_type, from_status, to_status, actor_role, note, created_at)
    values (new.request_id, 'SUBMITTED', null, 'SUBMITTED', new.entered_by_role,
            format('%s %s, %s', new.quantity, new.uom, new.request_type), new.submitted_at);

    -- What the desk decided, and why.
    reason := case
        when new.status = 'PENDING_APPROVAL'
            then format('Regular, %s is over the %s limit: needs Buyer approval', cost_text, limit_text)
        when new.request_type = 'REGULAR'
            then format('Regular, %s is within the %s limit: auto-approved', cost_text, limit_text)
        else format('%s, %s: skips approval, Buyer reviews afterward', new.request_type, cost_text)
    end;
    insert into request_events (request_id, event_type, from_status, to_status, actor_role, note, created_at)
    values (new.request_id, 'TRIAGED', 'SUBMITTED', new.status, 'SYSTEM',
            format('Routed as %s. %s', new.route, reason), new.submitted_at);

    -- Rule 3: STAT pages. After hours there is no Dispatch desk to answer, so go straight to level 3.
    if new.request_type = 'STAT' then
        if after_hours then
            insert into pages (request_id, level, paged_role, reason, paged_at)
            values (new.request_id, 3, 'ON_CALL_ADMIN', 'STAT after hours', new.submitted_at);
        else
            insert into pages (request_id, level, paged_role, reason, paged_at)
            values (new.request_id, 1, 'DISPATCH', 'New STAT request', new.submitted_at);
        end if;
    end if;

    return null;   -- the return value of an AFTER trigger is ignored
end $$;


drop trigger if exists triage_request on requests;
create trigger triage_request
    before insert on requests
    for each row execute function triage_request();

drop trigger if exists log_new_request on requests;
create trigger log_new_request
    after insert on requests
    for each row execute function log_new_request();
