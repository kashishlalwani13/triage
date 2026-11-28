"""Set up a Triage database from scratch in one command: tables, data, rules, schedule, security and demo data.

Run:  python src/setup_database.py
      TRIAGE_ENV_FILE=.env.test python src/setup_database.py   (use another .env file, e.g. a second project)

Every step is safe to re-run. If the database already has requests, the two demo-data steps are skipped, because
they replace simulated purchasing documents and simulation results (and any decisions made on them).
Stops at the first step that fails and says which one.
"""

import subprocess
import sys
import time

import psycopg

from check_connection import get_database_url

STEPS = [
    ("sql/schema.sql",               "Create the tables"),
    ("src/load_master_data.py",      "Load real FDA devices and synthetic suppliers, units, par levels"),
    ("sql/build_uom_conversions.sql", "Build unit conversions from FDA packaging"),
    ("src/sync_settings.py",         "Copy the rule book into the settings table"),
    ("sql/request_rules.sql",        "Routing, approval and first-page rules"),
    ("sql/escalation.sql",           "Escalation function and the target (SLA) view"),
    ("sql/request_actions.sql",      "Who may do what on the board"),
    ("sql/duplicate_check.sql",      "Possible-duplicate warning"),
    ("sql/refresh_demo.sql",         "Demo board refresh function"),
    ("sql/schedule.sql",             "Schedule escalation every 10 s and the daily demo refresh (pg_cron)"),
    ("sql/mock_erp.sql",             "Mock ERP function (secret key only)"),
    ("sql/integration.sql",          "Integration log column and ERP status label"),
    ("sql/three_way_match.sql",      "Three-way match and its triggers"),
    ("sql/ap_actions.sql",           "AP Clerk rules and exception views"),
    ("sql/call_center_sim.sql",      "Path simulation results table"),
    ("sql/security.sql",             "Lock the public web API (last, so it covers everything)"),
]
DEMO_STEPS = [
    ("src/simulate_procurement.py",  "Demo data: 60 synthetic purchase orders, receipts and invoices"),
    ("src/call_center_sim.py",       "Demo data: simulate a week of requests through phone, form and mixed"),
]


def run_step(path: str) -> None:
    command = [sys.executable, "src/run_sql.py", path] if path.endswith(".sql") else [sys.executable, path]
    subprocess.run(command, check=True, capture_output=True, text=True)


def database_has_requests() -> bool:
    try:
        with psycopg.connect(get_database_url()) as conn:
            return conn.execute("select exists (select 1 from requests)").fetchone()[0]
    except psycopg.errors.UndefinedTable:
        return False   # a brand-new database: no tables yet


def main() -> None:
    steps = list(STEPS)
    if database_has_requests():
        print("This database already has requests: skipping the demo-data steps (they would replace simulated data).")
    else:
        steps += DEMO_STEPS

    started = time.time()
    for number, (path, what) in enumerate(steps, start=1):
        print(f"[{number:>2}/{len(steps)}] {what}  ({path})", flush=True)
        try:
            run_step(path)
        except subprocess.CalledProcessError as error:
            print(f"\nStep {number} failed: {path}\n{error.stderr or error.stdout}")
            sys.exit(1)

    print(f"\nDone in {time.time() - started:.0f} s. Check it:  python src/run_sql.py sql/checks/row_counts.sql")
    print("Then run the app:  streamlit run app/Home.py")


if __name__ == "__main__":
    main()
