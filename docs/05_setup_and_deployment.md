# 5. Setup and deployment

Anyone can run Triage with a free Supabase project and Python 3.11+.

## 1. Get the code and install

```bash
git clone https://github.com/kashishlalwani13/triage.git
cd triage
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Connect your database

1. Create a free project at [supabase.com](https://supabase.com).
2. Copy `.env.example` to `.env`.
3. In Supabase → **Connect** → **Session pooler**, copy the connection string into `DATABASE_URL`, with your
   database password in place of `[YOUR-PASSWORD]`. Use letters and numbers only in the password: symbols like
   `#`, `@` and `/` break connection strings.
4. Check it: `python src/check_connection.py`

5. For the ERP integration, also fill in `SUPABASE_URL` (Project Settings → Data API) and `SUPABASE_SECRET_KEY`
   (Project Settings → API Keys → Secret keys). The secret key is server-side only: never put it in a browser or a
   commit.

`.env` holds your password and secret key. It is listed in `.gitignore` and must never be committed.

## 3. Build the database

Run these in order. Each step is safe to re-run.

| Step | Command | What it does |
| --- | --- | --- |
| 1 | `python src/run_sql.py sql/schema.sql` | Creates the 22 tables |
| 2 | `python src/load_master_data.py` | Loads the real FDA device snapshot (`data/gudid_sample.json`) and synthetic suppliers, units and par levels |
| 3 | `python src/run_sql.py sql/build_uom_conversions.sql` | Builds unit-of-measure conversions from FDA packaging |
| 4 | `python src/sync_settings.py` | Copies the rule book into the `settings` table |
| 5 | `python src/run_sql.py sql/request_rules.sql` | Routing, approval and first-page triggers |
| 6 | `python src/run_sql.py sql/escalation.sql` | Escalation function and the SLA view |
| 7 | `python src/run_sql.py sql/request_actions.sql` | Who may do what, and the action function |
| 8 | `python src/run_sql.py sql/duplicate_check.sql` | Possible-duplicate check for new requests |
| 9 | `python src/run_sql.py sql/schedule.sql` | Schedules escalation every 10 s with pg_cron, and a daily log cleanup |
| 10 | `python src/run_sql.py sql/security.sql` | Locks the public web API (row-level security, no API-role access) |
| 11 | `python src/run_sql.py sql/mock_erp.sql` | The mock ERP function, callable only with the secret key |
| 12 | `python src/run_sql.py sql/integration.sql` | Integration log column and the ERP status label shown on screens |
| 13 | `python src/run_sql.py sql/three_way_match.sql` | The three-way match function (runs it with and without conversion) |
| 14 | `python src/run_sql.py sql/ap_actions.sql` | AP Clerk rules, the action function, and the exception views |
| 15 | `python src/simulate_procurement.py` then step 13 again | Synthetic purchase orders, receipts and invoices, then matches them |

Optional: `python src/fetch_gudid.py` downloads a fresh device sample from openFDA. The committed snapshot is used
by default, so everyone gets the same devices.

Check the build: `python src/run_sql.py sql/checks/row_counts.sql`

## 4. Run the app locally

```bash
streamlit run app/Home.py
```

It opens at http://localhost:8501. The ERP worker starts inside the app automatically when `SUPABASE_URL` and
`SUPABASE_SECRET_KEY` are set. To run it on its own instead: `python src/erp_worker.py` (or `--once` to send what's
waiting and stop).

Useful extras:

- `python src/integration_proof.py`: sends 100 synthetic requests through the real HTTP path and prints the
  retry and duplicate counts, then removes them.
- `python src/erp_probe.py`: forces each ERP outcome once and shows what the worker sees.
- Tests: `python src/run_sql.py sql/tests/<file>.sql` (six suites).

## 5. Change the rules

Edit `config/settings.yaml`, then run `python src/sync_settings.py`. The rules read the new values straight away.

To demo escalation fast, set `clock.seconds_per_minute: 1` (one "minute" lasts one second), sync, and a STAT
request climbs all three levels in about 15 seconds. Set it back to `60` and sync again afterward.

## 6. Update the diagrams

Diagrams are written as Mermaid text inside `docs/*.md`. After editing one, run `python src/render_diagrams.py`
(needs Google Chrome) to regenerate the images in `docs/diagrams/` that the app displays.

## 7. Deploy (Streamlit Community Cloud)

1. Push the repo to GitHub.
2. At [share.streamlit.io](https://share.streamlit.io), **Create app** → choose the repo, branch `main`, main file
   `app/Home.py`.
3. **Advanced settings → Secrets**, add these lines (TOML format, so values are in quotes):
   ```toml
   DATABASE_URL = "postgresql://...your connection string..."
   SUPABASE_URL = "https://your-project-ref.supabase.co"
   SUPABASE_SECRET_KEY = "your secret key"
   ```
   Secrets stay on the server; visitors' browsers never receive them.
4. Deploy. Every push to `main` redeploys automatically.

Work happens on a `dev` branch and is merged into `main` when tested, so the live demo stays stable.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| "failed to resolve host" | A symbol in the password cut the connection string short | Reset the database password to letters and numbers |
| Connection works in one terminal but not another | The terminal kept an old copy of `.env` | The scripts load `.env` with override; open a new terminal |
| "server closed the connection unexpectedly" | Supabase closed an idle connection | The app reconnects and retries automatically |
| STAT requests never escalate | Escalation job not scheduled | Run `sql/schedule.sql`, then check `sql/checks/cron_runs.sql` |
| Secrets box says "invalid TOML" | Value pasted without quotes | Put the connection string in double quotes |
| ERP order stays "Queued" | The worker isn't running, or the secret key is missing | Check `SUPABASE_URL` and `SUPABASE_SECRET_KEY`; the app log says "ERP worker started" |
| A request shows "Failed: in error queue" | Every retry failed | See `integration_errors` and `integration_log` for the error |
