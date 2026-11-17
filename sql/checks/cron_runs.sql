-- The last 5 runs of the escalation job: did it run, and did it succeed?
select d.start_time, d.status, d.return_message
from cron.job_run_details d
join cron.job j on j.jobid = d.jobid
where j.jobname = 'escalate-stat-requests'
order by d.start_time desc
limit 5;
