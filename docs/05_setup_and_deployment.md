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

One command builds everything: tables, real FDA devices, unit conversions, rules, the escalation schedule, the mock
ERP, the matcher, security, and demo data.

```bash
python src/setup_database.py
```

It takes about a minute and prints each of its 17 steps. Every step is safe to re-run. If the database already
has requests, the two demo-data steps are skipped so nothing you created is replaced. It stops at the first step
that fails and says which one.

| Steps | What they do |
| --- | --- |
| 1–4 | Create the 23 tables, load the real FDA device snapshot (`data/gudid_sample.json`) with synthetic suppliers, units and par levels, build unit conversions from FDA packaging, and copy the rule book into `settings` |
| 5–9 | Routing, approval and first-page triggers; the escalation function and target view; who may do what; the possible-duplicate check; escalation every 10 s with pg_cron |
| 10–14 | The mock ERP function (secret key only); the ERP status label; the three-way match and its triggers; AP Clerk rules; the simulation results table |
| 15 | Lock the public web API (row-level security, no API-role access), last so it covers everything |
| 16–17 | Demo data: 60 synthetic purchase orders with receipts and invoices (matched on arrival), and one simulated week through both request paths |

Each step is a file you can also run on its own, for example `python src/run_sql.py sql/three_way_match.sql`.
The list is in `src/setup_database.py`.

To try it on a second project without touching your main one, put that project's `DATABASE_URL=` line in a file
such as `.env.test` and run `TRIAGE_ENV_FILE=.env.test python src/setup_database.py`. The script refuses to run
if that file is missing or has no `DATABASE_URL=` line, instead of falling back to your main database.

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
- `python src/simulate_procurement.py --stream 10`: for 10 minutes, adds a synthetic delivery and invoice every
  10 seconds, including for POs created from nurses' requests, so you can watch matching and automatic release live.
- `python src/call_center_sim.py`: re-runs the phone vs form vs mixed simulation.
- Tests: `python src/run_sql.py sql/tests/<file>.sql` (eight suites).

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
| Setup says "has no line starting with DATABASE_URL=" | The env file has the connection string without its name | Start the line with `DATABASE_URL=` |
| Every card on the board is "Breached" | Demo requests were left open for days | A daily job (05:00 Chicago) refreshes requests older than a day; to do it now: `python src/run_sql.py sql/refresh_demo.sql` (nothing is deleted) |
| Setup skipped the demo data | The database already has requests | Expected: demo data only goes into an empty database |
