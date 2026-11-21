# Triage

**Hospital supply requests and invoice control, without the phone call.**

**Live demo:** https://triage-demo.streamlit.app  ·  Status: working prototype

Nurses request supplies directly instead of phoning a supply call center. The database triages every request the
moment it's saved, sends approved requests to an ERP safely, and checks supplier invoices after converting units
of measure.

- **Routes and approves:** stock items are picked and delivered; non-stock items become supplier requisitions.
  Regular requests over the limit go to a Buyer.
- **Escalates** STAT requests nobody acts on: Dispatch → Buyer (5 min) → On-Call Supply Chain Administrator (15 min),
  on a schedule inside the database.
- **Sends to a mock ERP without duplicates:** every request carries an idempotency key, retries wait 1 s, 2 s, 4 s,
  and what still fails goes to an error queue. A retry after a lost reply gets the existing order back.
- **Three-way matches invoices in base units,** so "1 box at $50" and "100 each at $0.50" match instead of raising
  a false exception. An AP Clerk works what's left.

## Results (from running the system)

| What was run | Result |
| --- | --- |
| 100 synthetic requests through the real HTTP path, with the mock ERP failing on purpose | 105 calls, 5 timeouts retried, 3 retries got back an order the ERP had already saved, **0 duplicate orders** |
| 64 synthetic invoice lines for real FDA devices, matched with and without unit conversion | **24 exceptions vs 39**: conversion avoided **15 false exceptions**, and found every planted problem |
| Test suites (expected vs actual, run against the database) | **41 of 41 checks pass** across six suites |

The ERP run also surfaced something worth knowing: Supabase's API gateway retried failed calls on its own (one
request reached the database as six attempts). Retries happen at layers you don't control, so being safe to repeat
has to be a property of the receiving call.

## Try it in 3 minutes

1. Sidebar → **Nurse** → **Nurse Request** → pick an item → **STAT** → Submit. Watch **ERP order** change from
   Queued to an order number.
2. Sidebar → **Dispatch** → **Board** → **Acknowledge**, then **Delivered**.
3. Sidebar → **AP Clerk** → **Invoice match** → try **Approve payment** without a reason (refused), then with one.
4. **Dashboard** → false exceptions avoided, ERP retries, STAT use by unit.

## Documentation

| Stage | Document |
| --- | --- |
| Requirements | [docs/01_requirements.md](docs/01_requirements.md) |
| Design | [docs/02_design.md](docs/02_design.md): architecture, data model, flows, ERP integration, matching, decisions |
| User guide | [docs/03_user_guide.md](docs/03_user_guide.md) |
| Testing | [docs/04_testing.md](docs/04_testing.md): 41 of 41 checks passing, plus the proof runs |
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
dashboard is a what-if model with stated assumptions, not a measurement. This is an open-source reference build and
simulation, not a product in use at any hospital.

## License

MIT
