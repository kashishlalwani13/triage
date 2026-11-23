# Contributing to Triage

Thanks for taking a look. Triage is a reference build: hospital supply requests, a mock ERP integration and
unit-of-measure-aware three-way matching, with the business rules in PostgreSQL. Contributions that keep it
readable and honest are welcome.

## Get it running

Follow [docs/05_setup_and_deployment.md](docs/05_setup_and_deployment.md). In short: create a free Supabase
project, copy `.env.example` to `.env`, then run `python src/setup_database.py` and `streamlit run app/Home.py`.

Use your own Supabase project for development. Never commit `.env` or any file with a connection string or key.

## How the code is organized

| Folder | What lives there |
| --- | --- |
| `sql/` | Tables, business rules (triggers, functions, views), `checks/` (saved queries) and `tests/` |
| `src/` | Setup, data loading, the ERP worker, simulators |
| `app/` | Streamlit pages: screens only, no business rules |
| `config/settings.yaml` | Limits, targets and timings (design choices) |
| `docs/` | Requirements, design, user guide, testing, setup, roadmap |

**Rules belong in SQL.** If a change decides something (routing, approval, matching, who may act), put it in the
database so every client follows it, and keep the page as a thin screen.

## Before you open a pull request

1. Run every test suite against your project. Each prints expected next to actual, then is rolled back, so no
   test rows are left behind:
   ```bash
   for t in sql/tests/*.sql; do python src/run_sql.py "$t"; done
   ```
2. If you change a rule, add or update a test row that proves it, including a case that must be refused.
3. If you add a table or setting, add it to `src/setup_database.py` (or `config/settings.yaml`) so a fresh setup
   still works, and mark synthetic tables `-- SYNTHETIC` in their schema comment.
4. If you change a number shown in the docs, re-run the check that produces it (`sql/checks/`). Numbers in the
   docs come only from running the system.
5. Keep functions short, names clear, and comments about *why*.

## Ground rules for data

- Device data is real FDA GUDID data. Don't add or edit device records by hand.
- Everything else (units, people, suppliers, prices, documents, timings) is synthetic and must be labeled so.
- The ERP is a mock. Don't name it after, or describe it as, any real product.

## Good first issues

- **Error-queue screen:** list `integration_errors` in the app with a "retry" action for an authorized role.
- **Credit notes:** a `credit_notes` table, and release a `PRICE_VAR` or `QTY_OVER_RECEIPT` exception
  automatically when a credit covers the difference (logged as SYSTEM, like the receipt release).
- **Partial receipts on the board:** show received vs ordered base units for each PO line.
- **A test for the path simulation:** fixed seed in, known summary out.
- **CSV export** of the dashboard's saved queries.

## Reporting a problem

Open an issue with what you ran, what you expected, and what happened (the error message, without any connection
string or key).

By contributing, you agree your contribution is licensed under the [MIT License](LICENSE).
