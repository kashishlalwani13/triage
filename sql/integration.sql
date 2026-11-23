-- Integration support for src/erp_worker.py. Requires sql/schema.sql. Safe to re-run.

-- Record when a retry found the record the ERP had already saved (the "reply lost" case).
-- That's the proof that a retry after a timeout did not create a duplicate.
alter table integration_log add column if not exists erp_already_had_it boolean;

comment on column integration_log.erp_already_had_it is
    'true = the ERP returned an existing record for this idempotency key instead of creating a new one';

-- What the nurse and the Board see about the ERP, in plain words. One function, so every screen says the same thing.
-- The ERP number comes from our own integration log (the ERP's reply), not from reading the ERP's tables.
create or replace function erp_label(p_request_id bigint) returns text
language sql stable as $$
    select case r.erp_status
        when 'SENT'    then (select l.erp_number from integration_log l
                             where l.request_id = r.request_id and l.succeeded
                             order by l.log_id desc limit 1)
                            -- non-stock requests also show the purchase order the ERP created
                            || coalesce(' · ' || (select p.po_number from erp_requisitions e
                                                   join purchase_orders p on p.erp_req_id = e.erp_req_id
                                                   where e.request_id = r.request_id limit 1), '')
        when 'SENDING' then 'Sending'
        when 'FAILED'  then 'Failed: in error queue'
        else case when r.status = 'PENDING_APPROVAL'          then 'After approval'
                  when r.status in ('REJECTED', 'CANCELLED')  then 'Not sent'
                  else 'Queued' end
    end
    from requests r where r.request_id = p_request_id
$$;
revoke execute on function erp_label(bigint) from public, anon, authenticated;

select column_name, data_type
from information_schema.columns
where table_name = 'integration_log'
order by ordinal_position;
