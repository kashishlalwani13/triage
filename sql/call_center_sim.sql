-- Results of src/call_center_sim.py: the same simulated week of requests through three paths: all direct, all by
-- phone (call center), and mixed (phone for STAT, the form for everything else). Requires sql/schema.sql.
-- Safe to re-run (keeps existing results).

-- SYNTHETIC: one row per simulated request per path. Not real requests: they never touch the requests table.
create table if not exists call_center_sim_results (
    sim_id          bigint generated always as identity primary key,
    request_no      integer not null,       -- the same number on every path = the same simulated need
    request_type    text not null check (request_type in ('STAT', 'EMERGENCY_REPLENISHMENT', 'REGULAR')),
    path            text not null,          -- DIRECT, CALL_CENTER or MIXED (checked below)
    after_hours     boolean not null,
    needed_at_min   numeric(10,2) not null, -- minutes from the start of the simulated week
    minutes_to_erp  numeric(10,2) not null, -- from "the nurse needs it" to "the ERP has it"
    fulfil_min      numeric(10,2) not null, -- same value on every path for the same request
    target_min      integer not null,
    target_met      boolean not null,       -- minutes_to_erp + fulfil_min within the target
    entry_error     text check (entry_error in ('WRONG_ITEM', 'WRONG_UOM', 'WRONG_QUANTITY')),
    unique (request_no, path)
);
-- The allowed paths. Written as its own constraint so an existing table is upgraded too (MIXED added 2026-11-27).
alter table call_center_sim_results drop constraint if exists call_center_sim_results_path_check;
alter table call_center_sim_results add constraint call_center_sim_results_path_check
    check (path in ('DIRECT', 'CALL_CENTER', 'MIXED'));

comment on table call_center_sim_results is
    'SYNTHETIC: simulated comparison of the direct, call-center and mixed paths. Phone-side timings and error rates are assumptions from config/settings.yaml.';

-- Same lock as every other table (sql/security.sql): no access through the public web API.
alter table call_center_sim_results enable row level security;
revoke all on call_center_sim_results from anon, authenticated;

select count(*) as rows_so_far from call_center_sim_results;
