-- Test the mock ERP (sql/mock_erp.sql) with expected vs actual, forcing each outcome instead of rolling the dice.
-- Test records use negative request ids (-1, -2, -3) so they can never be confused with real requests.
-- Safe to re-run: earlier test records are deleted first. Takes about 4 seconds (the slow-reply step waits on purpose).

-- Test records may own a PO (non-stock items get one automatically), so remove those first.
delete from po_lines where po_id in (select po_id from purchase_orders where erp_req_id in
    (select erp_req_id from erp_requisitions where request_id < 0));
delete from purchase_orders where erp_req_id in (select erp_req_id from erp_requisitions where request_id < 0);
delete from erp_requisitions where request_id < 0;

create temp table results (step integer, what text, expected text, actual text);

do $$
declare
    reply  json;
    first_number text;
begin
    -- 1-2. Normal call, then the same ticket number again: the second call must get the SAME record back.
    reply := mock_erp_create_requisition('00000000-0000-0000-0000-0000000e0001', -1, 1, 2, 'EA', 'OK');
    first_number := reply->>'erp_number';
    insert into results values (1, 'New key: a new ERP record is created', 'created',
        case when (reply->>'already_existed')::boolean then 'already existed' else 'created' end);

    reply := mock_erp_create_requisition('00000000-0000-0000-0000-0000000e0001', -1, 1, 2, 'EA', 'OK');
    insert into results values (2, 'Same key again: the same ERP number comes back', 'same number',
        case when reply->>'erp_number' = first_number then 'same number' else 'different number' end);

    -- 3. "Never arrived": the call errors and nothing is saved.
    begin
        perform mock_erp_create_requisition('00000000-0000-0000-0000-0000000e0002', -2, 1, 2, 'EA', 'FAIL');
        insert into results values (3, 'ERP unavailable: error raised', 'error', 'no error');
    exception when others then
        insert into results values (3, 'ERP unavailable: error raised', 'error', 'error');
    end;

    -- 4-5. "Reply lost": the reply is slow (4 s), but the record IS saved. The retry must find it, not create a second.
    perform mock_erp_create_requisition('00000000-0000-0000-0000-0000000e0003', -3, 1, 2, 'EA', 'LOST');
    reply := mock_erp_create_requisition('00000000-0000-0000-0000-0000000e0003', -3, 1, 2, 'EA', 'OK');
    insert into results values (5, 'Retry after a lost reply: existing record returned', 'already existed',
        case when (reply->>'already_existed')::boolean then 'already existed' else 'created' end);
end $$;

insert into results select 4, 'ERP unavailable: nothing saved', '0 records',
    count(*) || ' records' from erp_requisitions where request_id = -2;
insert into results select 6, 'Ticket numbers used twice: one record each', '0 duplicates',
    count(*) || ' duplicates' from (select idempotency_key from erp_requisitions where request_id < 0
                                    group by idempotency_key having count(*) > 1) d;

select step, what, expected, actual,
       case when expected = actual then 'Pass' else 'FAIL' end as result
from results order by step;
