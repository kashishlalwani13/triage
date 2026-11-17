-- Who may do what to a request, and the one function that does it.
-- The board page asks allowed_actions() which buttons to show, and calls act_on_request() when one is pressed.
-- Both read the same rules below, so the screen and the database can never disagree.
-- Requires sql/request_rules.sql. Safe to re-run.


-- The rule list. One row = "this role may do this action, from this status, on this kind of request".
--   from_status null   -> any status       to_status null      -> status doesn't change (a review note)
--   route null         -> any route        request_types null  -> any type
create or replace view action_rules as
select * from (values
    -- Dispatch picks and delivers stock requests of every type.
    ('ACKNOWLEDGE', 'DISPATCH',      'APPROVED',         'ACKNOWLEDGED', 'STOCK_REQUEST', null),
    ('FULFILL',     'DISPATCH',      'APPROVED',         'FULFILLED',    'STOCK_REQUEST', null),
    ('FULFILL',     'DISPATCH',      'ACKNOWLEDGED',     'FULFILLED',    'STOCK_REQUEST', null),

    -- Buyer: approves big Regular requests, expedites urgent supplier orders, answers STAT pages,
    -- and reviews every STAT / Emergency request afterward (they skipped approval).
    ('APPROVE',     'BUYER',         'PENDING_APPROVAL', 'APPROVED',     null,            null),
    ('REJECT',      'BUYER',         'PENDING_APPROVAL', 'REJECTED',     null,            null),
    ('ACKNOWLEDGE', 'BUYER',         'APPROVED',         'ACKNOWLEDGED', null,            'STAT'),
    ('EXPEDITE',    'BUYER',         'APPROVED',         'EXPEDITED',    'REQUISITION',   'STAT,EMERGENCY_REPLENISHMENT'),
    ('EXPEDITE',    'BUYER',         'ACKNOWLEDGED',     'EXPEDITED',    'REQUISITION',   'STAT,EMERGENCY_REPLENISHMENT'),
    ('POST_REVIEW', 'BUYER',         null,               null,           null,            'STAT,EMERGENCY_REPLENISHMENT'),

    -- On-Call Admin: final escalation for STAT, can do whatever gets the item to the patient.
    ('ACKNOWLEDGE', 'ON_CALL_ADMIN', 'APPROVED',         'ACKNOWLEDGED', null,            'STAT'),
    ('FULFILL',     'ON_CALL_ADMIN', 'APPROVED',         'FULFILLED',    'STOCK_REQUEST', 'STAT'),
    ('FULFILL',     'ON_CALL_ADMIN', 'ACKNOWLEDGED',     'FULFILLED',    'STOCK_REQUEST', 'STAT'),
    ('EXPEDITE',    'ON_CALL_ADMIN', 'APPROVED',         'EXPEDITED',    'REQUISITION',   'STAT'),
    ('EXPEDITE',    'ON_CALL_ADMIN', 'ACKNOWLEDGED',     'EXPEDITED',    'REQUISITION',   'STAT')
) as rules (action, role, from_status, to_status, route, request_types);


-- The buttons this role may press on this request right now.
create or replace function allowed_actions(p_request_id bigint, p_role text)
returns table (action text, to_status text)
language sql stable as $$
    select a.action, coalesce(a.to_status, r.status)
    from requests r
    join action_rules a
      on a.role = p_role
     and (a.from_status   is null or a.from_status = r.status)
     and (a.route         is null or a.route = r.route)
     and (a.request_types is null or r.request_type = any (string_to_array(a.request_types, ',')))
    where r.request_id = p_request_id
      -- A review happens once.
      and not (a.action = 'POST_REVIEW' and exists (
              select 1 from request_events e where e.request_id = r.request_id and e.event_type = 'POST_REVIEW'))
$$;


-- Do one action: check it's allowed, change the status, write the history. Returns the new status.
create or replace function act_on_request(p_request_id bigint, p_action text, p_role text, p_note text default null)
returns text
language plpgsql as $$
declare
    old_status text;
    new_status text;
begin
    -- Lock the row: if two people click at the same moment, the second waits and then sees the new status.
    select status into old_status from requests where request_id = p_request_id for update;
    if old_status is null then
        raise exception 'Request % does not exist', p_request_id;
    end if;

    select a.to_status into new_status from allowed_actions(p_request_id, p_role) a where a.action = p_action;
    if new_status is null then
        raise exception '% can''t % request % while it is %', p_role, lower(p_action), p_request_id, old_status;
    end if;

    update requests set status = new_status where request_id = p_request_id;

    insert into request_events (request_id, event_type, from_status, to_status, actor_role, note)
    values (p_request_id,
            case when p_action = 'POST_REVIEW' then 'POST_REVIEW' else new_status end,
            old_status, new_status, p_role, p_note);
    return new_status;
end $$;
