-- Run the STAT escalation check inside the database every 10 seconds, using pg_cron
-- (a scheduler built into Supabase's Postgres), so escalation keeps working around the clock without anything
-- running on a laptop. Requires sql/escalation.sql and sql/refresh_demo.sql. Safe to re-run: scheduling a job with the same name updates it.
-- If two checks ever overlap, the unique index pages_one_per_level still pages a request only once per level.

create extension if not exists pg_cron;

select cron.schedule(
    'escalate-stat-requests',          -- job name
    '10 seconds',                      -- how often
    'select escalate_stat_requests()'  -- what to run
);

-- pg_cron logs every run (about 8,600 a day at 10 s). Keep one day of history so the free database doesn't fill up.
select cron.schedule(
    'purge-cron-history',
    '0 3 * * *',                       -- daily at 03:00 UTC
    $$delete from cron.job_run_details where end_time < now() - interval '1 day'$$
);

-- Demo only: every morning, make stale open requests look recent again (sql/refresh_demo.sql), so visitors never
-- find a board where everything is red. 11:00 UTC is 05:00 in Chicago (06:00 in summer).
select cron.schedule(
    'refresh-demo',
    '0 11 * * *',
    'select refresh_demo()'
);

-- Show the scheduled jobs so the run confirms them.
select jobid, jobname, schedule, command, active
from cron.job
where jobname in ('escalate-stat-requests', 'purge-cron-history', 'refresh-demo')
order by jobid;
