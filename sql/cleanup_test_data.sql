-- Remove the rows the test scripts create (TEST A–D, CLOCK TEST E–I, ACTION TEST S/R, DUP TEST), so the demo board is tidy.
-- Only touches requests whose requester name marks them as test data. Safe to re-run.

create temp table test_requests as
select request_id from requests
where requested_by like 'TEST %' or requested_by like 'CLOCK TEST%' or requested_by like 'ACTION TEST%'
   or requested_by like 'DUP TEST%';

delete from integration_log    where request_id in (select request_id from test_requests);
delete from integration_errors where request_id in (select request_id from test_requests);
delete from pages          where request_id in (select request_id from test_requests);
delete from request_events where request_id in (select request_id from test_requests);
delete from requests       where request_id in (select request_id from test_requests);

-- What's left: the remaining requests by who asked for them.
select requested_by, count(*) as requests
from requests
group by requested_by
order by requests desc;
