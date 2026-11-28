# Triage

**Hospital supply requests and invoice control: the form for routine requests, the phone for STAT.**

[![Live demo](https://img.shields.io/badge/live%20demo-Streamlit-7d2a3a)](https://triage-demo.streamlit.app)
[![License: MIT](https://img.shields.io/badge/license-MIT-d9b37c)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-4b5563)
![PostgreSQL on Supabase](https://img.shields.io/badge/PostgreSQL-Supabase-4b5563)
![Tests: 65 of 65](https://img.shields.io/badge/tests-65%20of%2065%20pass-2e7d32)

**Live demo:** https://triage-demo.streamlit.app  ·  Status: working prototype

![Invoice match: exceptions an AP Clerk works, after unit conversion avoided the false ones](docs/images/invoice_match.png)

Nurses request routine supplies through a form instead of phoning a supply call center, and keep the phone for
STAT, when their hands are full. The database triages every request the
moment it's saved, sends approved requests to an ERP safely, and checks supplier invoices after converting units
of measure.

- **Routes and approves:** stock items are picked and delivered; non-stock items become supplier requisitions.
  Regular requests over the limit go to a Buyer.
- **Escalates** STAT requests nobody acts on: Dispatch → Buyer (5 min) → On-Call Supply Chain Administrator (15 min),
  on a schedule inside the database.
- **Audits STAT instead of blocking it:** every STAT must say why, a Buyer judges the reason afterwards (justified or
  not STAT-worthy, with a note), and the dashboard shows each unit's not-STAT-worthy rate.
- **Sends to a mock ERP without duplicates:** every request carries an idempotency key, retries wait 1 s, 2 s, 4 s,
  and what still fails goes to an error queue. A retry after a lost reply gets the existing order back.
- **Three-way matches invoices in base units,** so "1 box at $50" and "100 each at $0.50" match instead of raising
  a false exception. Invoices are matched the moment they arrive; one held for missing goods is released
  automatically when the goods come in. An AP Clerk works what's left.

```mermaid
flowchart LR
    N["Nurse request"] --> DB[("PostgreSQL rules:<br/>route, approve, escalate")]
    DB --> W["ERP worker<br/>idempotency key, retries"]
    W --> E["Mock ERP<br/>requisition + PO"]
    E --> M{"Three-way match<br/>in base units"}
    R["Receipt"] --> M
    I["Supplier invoice"] --> M
    M -- matched --> P["Pay"]
    M -- exception --> A["AP Clerk"]
```

## Results (from running the system)

| What was run | Result |
| --- | --- |
| 100 synthetic requests through the real HTTP path, with the mock ERP failing on purpose | 105 calls, 5 timeouts retried, 3 retries got back an order the ERP had already saved, **0 duplicate orders** |
| 64 synthetic invoice lines for real FDA devices, matched with and without unit conversion | **24 exceptions vs 39**: conversion avoided **15 false exceptions** ($7,588.85 not held for no reason), and found every planted problem |
| One simulated week (840 synthetic requests) through three paths, same random draws | Phone only: 840 calls, 4.8% item or unit errors. **Mixed (STAT by phone, the rest by form): 116 calls (86% fewer), 0.6% errors.** Form only: 0 calls, 0%. A STAT reaches the ERP in 4.5 min (median) by phone on both phone paths, 1.5–1.6 min by form (it includes this system's measured send time, which differs slightly between databases) |
| Test suites (expected vs actual, run against the database) | **65 of 65 checks pass** across eight suites (53 of them also on a fresh project built by the setup script) |

These come from the seeded demo data, so `python src/setup_database.py` on a fresh project reproduces them exactly.
The live demo's dashboard moves on from there as visitors submit requests and new deliveries and invoices arrive.

The simulation also corrected an assumption: moving routine requests off the phone does **not** make STAT calls
faster in this model, because STAT calls already jump the queue. The gain is fewer calls and fewer entry errors, while
a nurse with her hands full can still phone a STAT.

The ERP run also surfaced something worth knowing: Supabase's API gateway retried failed calls on its own (one
request reached the database as six attempts). Retries happen at layers you don't control, so being safe to repeat
has to be a property of the receiving call.

## Run it yourself

You need Python 3.11+ and a free [Supabase](https://supabase.com) project.

```bash
git clone https://github.com/kashishlalwani13/triage.git && cd triage
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then paste your Supabase connection string and keys
python src/setup_database.py      # builds all 23 tables, rules and demo data in about a minute
streamlit run app/Home.py
```

Details, secrets and troubleshooting: [docs/05_setup_and_deployment.md](docs/05_setup_and_deployment.md).

## Try it in 3 minutes

1. Sidebar → **Nurse** → **Request supplies** → pick an item → **STAT** → Submit. Watch **ERP order** change from
   Queued to an order number.
2. Sidebar → **Dispatch** → **Supply board** → **Acknowledge**, then **Delivered**.
3. Sidebar → **AP Clerk** → **Invoice match** → try **Approve payment** without a reason (refused), then with one.
4. **Dashboard** → false exceptions avoided, ERP retries, the STAT audit by unit, and the simulated path comparison.

## Documentation

| Stage | Document |
| --- | --- |
| Requirements | [docs/01_requirements.md](docs/01_requirements.md) |
| Design | [docs/02_design.md](docs/02_design.md): architecture, data model, flows, ERP integration, matching, decisions |
| User guide | [docs/03_user_guide.md](docs/03_user_guide.md) |
| Testing | [docs/04_testing.md](docs/04_testing.md): 65 of 65 checks passing, plus the proof runs |
| Setup and deployment | [docs/05_setup_and_deployment.md](docs/05_setup_and_deployment.md) |
| Status and roadmap | [docs/06_status_and_roadmap.md](docs/06_status_and_roadmap.md) |

## Built with

PostgreSQL on Supabase (business rules as triggers, functions and views; pg_cron for escalation; the mock ERP as a
REST function) · Python (integration worker, data loading, simulation) · Streamlit · FDA GUDID device data via
openFDA

## About the data

Device names, manufacturers and packaging are **real FDA GUDID records** (201 devices). Units, nurses, suppliers,
prices, requests, purchase orders, receipts, invoices and timings are **synthetic**. The ERP is a **mock**, not any
real product. Targets and limits are design choices, not hospital standards. The call-center comparison on the
dashboard is a simulation with stated assumptions, not a measurement. This is an open-source reference build and
simulation, not a product in use at any hospital.

## What I'd do next

- **Credit notes:** release over-billed and price-variance invoices automatically when the supplier's credit arrives.
- **Error-queue screen:** retry or resolve integration errors from the app instead of SQL.
- **Packaging lookup:** type any medical device and see its FDA packaging as a conversion chart (case, box, each).
- **Real login:** in production, roles would come from the hospital's single sign-on groups; the role switcher
  stands in for that here.
- **Pilot measurement:** replace the simulated path comparison with before-and-after data from one unit.

## How it was built

Designed by **Kashish Lalwani**: the problem, the workflow, the rules, the integration and matching approach, and
every design decision. Built with **[Claude Code](https://claude.com/claude-code)** (Anthropic) as an AI pair
programmer. The tests and the numbers above come from running it.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md): setup, where rules live, how to test, and good first issues.

## License

[MIT](LICENSE), © 2026 Kashish Lalwani. Free to use, change and share; keep the copyright notice in copies.
Device data comes from the FDA's public GUDID database; everything else in the demo is synthetic.
