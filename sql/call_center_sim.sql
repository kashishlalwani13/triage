-- Results of src/call_center_sim.py: the same simulated week of requests through the direct path and the
-- call-center path. Requires sql/schema.sql. Safe to re-run (keeps existing results).

-- SYNTHETIC: one row per simulated request per path. Not real requests: they never touch the requests table.
create table if not exists call_center_sim_results (
    sim_id          bigint generated always as identity primary key,
    request_no      integer not null,       -- the same number on both paths = the same simulated need
    request_type    text not null check (request_type in ('STAT', 'EMERGENCY_REPLENISHMENT', 'REGULAR')),
    path            text not null check (path in ('DIRECT', 'CALL_CENTER')),
    after_hours     boolean not null,
    needed_at_min   numeric(10,2) not null, -- minutes from the start of the simulated week
    minutes_to_erp  numeric(10,2) not null, -- from "the nurse needs it" to "the ERP has it"
    fulfil_min      numeric(10,2) not null, -- same value on both paths for the same request
    target_min      integer not null,
    target_met      boolean not null,       -- minutes_to_erp + fulfil_min within the target
    entry_error     text check (entry_error in ('WRONG_ITEM', 'WRONG_UOM', 'WRONG_QUANTITY')),
    unique (request_no, path)
);
comment on table call_center_sim_results is
    'SYNTHETIC: simulated comparison of the direct and call-center paths. Phone-side timings and error rates are assumptions from config/settings.yaml.';

-- Same lock as every other table (sql/security.sql): no access through the public web API.
alter table call_center_sim_results enable row level security;
revoke all on call_center_sim_results from anon, authenticated;

select count(*) as rows_so_far from call_center_sim_results;
