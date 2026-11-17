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

-- Show the scheduled job so the run confirms it.
select jobid, jobname, schedule, command, active
from cron.job
where jobname = 'escalate-stat-requests';
