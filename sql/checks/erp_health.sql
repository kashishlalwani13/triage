-- ERP integration health in one row. Expected: duplicate_erp_orders = 0, always.
-- The dashboard's "ERP integration" tiles come from this query.

select (select count(*) from requests where erp_status = 'SENT')                                   as sent,
       (select count(*) from requests where erp_status in ('NOT_SENT', 'SENDING')
                                      and status in ('APPROVED', 'ACKNOWLEDGED', 'FULFILLED', 'EXPEDITED')) as waiting,
       (select count(*) from integration_log)                                                       as http_calls,
       (select count(*) from integration_log where not succeeded)                                   as failed_calls,
       (select count(*) from integration_log where erp_already_had_it)                              as retries_erp_already_had,
       (select count(*) from integration_errors where resolved_at is null)                          as in_error_queue,
       (select count(*) from purchase_orders where erp_req_id is not null)                          as pos_from_requests,
       (select count(*) from (select request_id from erp_requisitions group by request_id having count(*) > 1) d)
                                                                                                    as duplicate_erp_orders;
