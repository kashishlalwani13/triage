-- Run the STAT escalation check inside the database every 10 seconds, using pg_cron
-- (a scheduler built into Supabase's Postgres). This replaces keeping src/escalation_clock.py
-- running on a laptop, so escalation keeps working on the hosted demo around the clock.
-- Requires sql/escalation.sql. Safe to re-run: scheduling a job with the same name updates it.
--
-- Running both pg_cron and src/escalation_clock.py at once is harmless: the unique index
-- pages_one_per_level means a request can only be paged once per level.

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

-- Show the scheduled jobs so the run confirms them.
select jobid, jobname, schedule, command, active
from cron.job
where jobname in ('escalate-stat-requests', 'purge-cron-history')
order by jobid;
