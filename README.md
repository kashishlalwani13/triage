# Triage

**Hospital supply requests and invoice control, without the phone call.**

**Live demo:** https://triage-demo.streamlit.app  ·  Status: working prototype, in active development

Nurses request supplies directly instead of phoning a supply call center. The database triages every request the
moment it's saved:

- **Routes** it by item type: stock items are picked and delivered; non-stock items become supplier requisitions.
- **Approves** it automatically, unless it's a Regular request over the limit, which goes to a Buyer.
- **Escalates** STAT requests nobody acts on: Dispatch → Buyer (5 min) → On-Call Supply Chain Administrator (15 min).

Next: sending approved requests to a mock ERP with no duplicates and automatic retries, and three-way invoice
matching that converts units of measure first, so "1 box at $50" and "10 each at $5" match instead of raising a
false exception.

## Try it in 2 minutes

1. Sidebar → **Nurse** → **Nurse Request** → pick an item → **STAT** → Submit.
2. Sidebar → **Dispatch** → **Board** → **Acknowledge**, then **Delivered**.
3. Leave a STAT alone and watch the Buyer, then the On-Call Admin, get paged.

## Documentation

| Stage | Document |
| --- | --- |
| Requirements | [docs/01_requirements.md](docs/01_requirements.md) |
| Design | [docs/02_design.md](docs/02_design.md): architecture, data model, flows, decisions |
| User guide | [docs/03_user_guide.md](docs/03_user_guide.md) |
| Testing | [docs/04_testing.md](docs/04_testing.md): 19 of 19 checks passing |
| Setup and deployment | [docs/05_setup_and_deployment.md](docs/05_setup_and_deployment.md) |
| Status and roadmap | [docs/06_status_and_roadmap.md](docs/06_status_and_roadmap.md) |

## Built with

PostgreSQL on Supabase (business rules as triggers, functions and views; pg_cron for escalation) · Python ·
Streamlit · FDA GUDID device data via openFDA

## About the data

Device names, manufacturers and packaging are **real FDA GUDID records** (201 devices). Units, nurses, suppliers,
prices, requests and timings are **synthetic**. The ERP is a **mock**, not any real product. Targets and limits are
design choices, not hospital standards. This is an open-source reference build and simulation, not a product in
use at any hospital.

## License

MIT
