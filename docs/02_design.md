# 2. Design

## Architecture

```mermaid
flowchart LR
    U["Browser<br/>(any role)"] --> A["Streamlit app<br/>screens only"]
    A -- "SQL over a private<br/>connection string" --> DB[("Supabase PostgreSQL<br/>tables + business rules")]
    C["pg_cron<br/>every 10 s"] -- "escalate_stat_requests()" --> DB
    Y["config/settings.yaml<br/>rule book"] -- "sync_settings.py" --> DB
    F["FDA GUDID<br/>via openFDA"] -- "fetch + load" --> DB
    DB -. "next: REST call" .-> E["Mock ERP<br/>(not a real product)"]
```

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Screens | Streamlit (Python) | Collect input, show results, refresh every 5 s. **No business rules** |
| Rules and data | Supabase PostgreSQL | Tables, triggers, functions and views that decide routing, approval, escalation and permissions |
| Scheduler | pg_cron (inside Postgres) | Runs the escalation check every 10 seconds |
| Rule book | `config/settings.yaml` | Limits, targets and timings, copied into a `settings` table |
| Reference data | FDA GUDID via openFDA | Real devices and their packaging (box of 100, case of 10 boxes) |

**Why the rules live in the database:** the screen is only one way in. Rules in SQL apply to every path (the app,
tests, scripts, a future integration), are readable by an analyst, and can't be skipped by a bug in one screen.

## Data model

22 tables in four groups. Every synthetic table is labeled `SYNTHETIC` in its schema comment.

| Group | Tables | Notes |
| --- | --- | --- |
| **Configuration** | `settings` | Copy of the rule book |
| **Master data** | `items`, `item_packages`, `uom_conversions`, `suppliers`, `units`, `par_levels` | Items and packaging are real GUDID. Prices, suppliers, units and par levels are synthetic |
| **Requests** | `requests`, `request_events`, `pages` | The request, its full history, and every escalation page |
| **Mock ERP and AP** | `erp_requisitions`, `purchase_orders`, `po_lines`, `receipts`, `receipt_lines`, `invoices`, `invoice_lines` | Created now, used by the next modules |
| **Logs** | `integration_log`, `integration_errors`, `match_results`, `exceptions`, `exception_actions` | Created now, used by the next modules |

**Units of measure:** `uom_conversions` maps each item and unit (EA, BX, CS) to base units, built from GUDID
packaging. Cost, par checks and invoice matching all convert to base units first.

## What happens when a request is submitted

```mermaid
flowchart TD
    S["Nurse submits request"] --> K{"Idempotency key<br/>already saved?"}
    K -- yes --> X["Keep the existing request<br/>(no duplicate)"]
    K -- no --> R{"Item type?"}
    R -- stock --> SR["Route: STOCK REQUEST"]
    R -- "non-stock" --> RQ["Route: REQUISITION"]
    SR --> P{"Regular and<br/>over $1,000?"}
    RQ --> P
    P -- yes --> PA["Status: PENDING APPROVAL"]
    P -- no --> AP["Status: APPROVED"]
    AP --> T{"STAT?"}
    T -- "yes, business hours" --> L1["Page level 1: Dispatch"]
    T -- "yes, after hours" --> L3["Page level 3: On-Call Admin"]
    T -- no --> Q["Into the work queue"]
```

This runs inside the database, in two triggers (code that runs automatically when a row is saved):

- **Before the row is saved:** work out the cost (quantity × base units × price), the route and the status.
- **After the row is saved:** write the SUBMITTED and TRIAGED history events (TRIAGED includes the reason, e.g.
  "Regular, $6,058.40 is over the $1,000 limit"), and send the first STAT page.

## Request status lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING_APPROVAL: Regular over $1,000
    [*] --> APPROVED: everything else
    PENDING_APPROVAL --> APPROVED: Buyer approves
    PENDING_APPROVAL --> REJECTED: Buyer rejects
    APPROVED --> ACKNOWLEDGED: Dispatch / Buyer / On-Call
    APPROVED --> FULFILLED: delivered
    ACKNOWLEDGED --> FULFILLED: delivered
    APPROVED --> EXPEDITED: supplier order rushed
    ACKNOWLEDGED --> EXPEDITED: supplier order rushed
    FULFILLED --> [*]
    EXPEDITED --> [*]
    REJECTED --> [*]
```

Who may make each move is a list of rules in the database (the `action_rules` view). The Board shows a role
only the buttons those rules allow, and the function that performs the action checks the same rules again.

## STAT escalation ladder

```mermaid
flowchart LR
    N["STAT submitted"] --> L1["Level 1<br/>Dispatch"]
    L1 -- "not acknowledged<br/>in 5 min" --> L2["Level 2<br/>Buyer"]
    L2 -- "not resolved<br/>in 15 min" --> L3["Level 3<br/>On-Call Admin"]
    N -. "after hours" .-> L3
```

**Why a clock and not a trigger:** a trigger runs when data *changes*. "Nobody acted for 5 minutes" is the
*absence* of a change, so something has to look at the clock. pg_cron runs `escalate_stat_requests()` every
10 seconds. A unique index on (request, level) means a level can be paged only once, even if two checks overlap.

**Acknowledged and resolved are separate timers.** If Dispatch acknowledges but doesn't deliver, the Buyer page
is skipped (someone responded), but the 15-minute On-Call page still fires.

## Key design decisions

| Decision | Why | Trade-off |
| --- | --- | --- |
| Business rules in SQL | One source of truth for every client; readable by analysts | Harder to unit-test than app code, so SQL test scripts were written instead |
| Rule book in YAML, copied to a table | Humans edit one readable file; SQL rules read the table | A sync step is needed after edits |
| Store time in UTC, judge business hours in the hospital's time zone | Timestamps stay unambiguous; "after hours" means local hours | One time-zone setting per deployment |
| Scheduled escalation (pg_cron) | Time passing isn't a data change, so triggers can't catch it | Up to 10 s delay; acceptable for minute-level targets |
| Hide buttons **and** re-check in the database | The screen guides people; the database enforces. A missed check in one screen can't break the rules | The rules must be read in two places, so both read the same view |
| Row lock when acting on a request | If two people click at once, the second waits and sees the new status | Very short waits under contention |
| Idempotency key on every request | Retries and repeated clicks on the same request can't create a second row | One extra unique column |
| Lock the form after submit, plus a possible-duplicate warning | A key only stops the *same* submission; a person pressing Submit again is a *new* submission, so it needs its own guard | A nurse with a genuine second need confirms with one tick |
| Par warning, not a block | A nurse may have a real reason (a patient surge) | Relies on review instead of prevention |
| Simulation clock setting | Demos can run a 15-minute escalation in 15 seconds | Must be reset to real time after a demo |
