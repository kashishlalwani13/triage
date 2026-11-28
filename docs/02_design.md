# 2. Design

## Architecture

```mermaid
flowchart LR
    U["Browser<br/>(any role)"] --> A["Streamlit app<br/>screens only"]
    A -- "SQL over a private<br/>connection string" --> DB[("Supabase PostgreSQL<br/>tables + business rules")]
    C["pg_cron<br/>every 10 s"] -- "escalate_stat_requests()" --> DB
    Y["config/settings.yaml<br/>rule book"] -- "sync_settings.py" --> DB
    F["FDA GUDID<br/>via openFDA"] -- "fetch + load" --> DB
    A --- W["ERP worker<br/>(background thread)"]
    W -- "outbox: approved,<br/>not yet sent" --> DB
    W -- "HTTPS + idempotency key<br/>retries 1 s, 2 s, 4 s" --> E["Mock ERP function<br/>via Supabase REST<br/>(not a real product)"]
```

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Screens | Streamlit (Python) | Collect input, show results, refresh every 5 s. **No business rules** |
| Rules and data | Supabase PostgreSQL | Tables, triggers, functions and views that decide routing, approval, escalation and permissions |
| Scheduler | pg_cron (inside Postgres) | Runs the escalation check every 10 seconds, and a daily demo refresh |
| Integration | Python worker + Supabase REST | Sends approved requests to the mock ERP over HTTPS, retries, logs every attempt |
| Rule book | `config/settings.yaml` | Limits, targets and timings, copied into a `settings` table |
| Reference data | FDA GUDID via openFDA | Real devices and their packaging (box of 100, case of 10 boxes) |

**Why the rules live in the database:** the screen is only one way in. Rules in SQL apply to every path (the app,
tests, scripts, a future integration), are readable by an analyst, and can't be skipped by a bug in one screen.

## Data model

23 tables in five groups. Every synthetic table is labeled `SYNTHETIC` in its schema comment.

| Group | Tables | Notes |
| --- | --- | --- |
| **Configuration** | `settings` | Copy of the rule book |
| **Master data** | `items`, `item_packages`, `uom_conversions`, `suppliers`, `units`, `par_levels` | Items and packaging are real GUDID. Prices, suppliers, units and par levels are synthetic |
| **Requests** | `requests`, `request_events`, `pages` | The request, its full history, and every escalation page |
| **Mock ERP and AP** | `erp_requisitions`, `purchase_orders`, `po_lines`, `receipts`, `receipt_lines`, `invoices`, `invoice_lines` | ERP records from the integration; synthetic purchase orders, receipts and invoices for matching |
| **Logs** | `integration_log`, `integration_errors`, `match_results`, `exceptions`, `exception_actions` | Every ERP attempt, the error queue, match results (with and without conversion), and AP decisions |
| **Simulation** | `call_center_sim_results` | One simulated week of requests, each through three paths: phone, form, mixed (synthetic) |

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

Who may make each move is a list of rules in the database (the `action_rules` view). The Supply board shows a role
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

## Sending approved requests to the ERP

```mermaid
flowchart LR
    Q["Approved request<br/>ERP status: NOT SENT"] --> C["Worker claims it<br/>status: SENDING"]
    C --> H{"Call mock ERP<br/>same key every time"}
    H -- "reply in 2 s" --> S["SENT + ERP number<br/>shown to the nurse"]
    H -- "error or no reply" --> R{"Retries left?"}
    R -- "yes: wait 1, 2, 4 s" --> H
    R -- no --> F["FAILED<br/>integration_errors queue"]
```

Real integrations fail in two ways: the call never arrives (resend, no harm), or it arrives but the reply is lost.
The second causes duplicate orders, because the caller resends something that already exists. Triage handles both
the same way:

- **The key belongs to the request.** It is created with the request, before anything is sent. The worker never
  creates one, so every retry, by any worker or agent, carries the same key.
- **The ERP returns what it already has.** The mock ERP looks the key up first and returns the existing order if it
  finds one. A unique constraint on the key is the guarantee when two calls overlap: in testing, a retry arrived
  while the first save was still finishing, the lookup missed it, and the constraint rejected the second insert.
- **Failures on purpose.** The mock ERP refuses 10% of calls before saving and answers 5% too slowly after saving
  (4 s, longer than the worker's 2 s wait), so both kinds of failure happen in every run.
- **Retries you didn't build.** Supabase's logs showed one HTTP request from the worker reaching the database as
  six failed attempts: the API gateway retried failed calls on its own. That is why "safe to repeat" has to be a
  property of the receiving call, not a promise from the caller.
- **From request to purchase order.** When the ERP creates a record for a non-stock requisition, it also creates
  the purchase order (REQ-000120 becomes PO-000120), once, in the same call. The nurse's screen shows both numbers,
  and that PO is later received and invoiced like any other.
- **Detection at the edges.** Systems beyond the ERP (a supplier over EDI, a bank) may not honor the key, so a
  reconciliation check follows the request number onto ERP records, POs and invoices and flags any doubles.

## Three-way match with unit conversion

Each invoice line is compared with its PO line and everything received against it, after converting all three to
base units (eaches) with `uom_conversions`. The first check that applies sets the reason code:

| Order | Check | Reason code | Exception? |
| --- | --- | --- | --- |
| 1 | Same supplier sent this invoice number before | `DUP_INVOICE` | Yes |
| 2 | Nothing received yet | `NO_RECEIPT` | Yes |
| 3 | A unit can't be converted | `UOM_NO_CONVERSION` | Yes |
| 4 | This line plus earlier invoices on the PO line bill more than was received | `QTY_OVER_RECEIPT` | Yes |
| 5 | Price per each more than 2% from the PO | `PRICE_VAR` | Yes |
| 6 | Units differed, matched after conversion | `UOM_CONVERTED` | No |
| 7 | Units the same, matched | `MATCHED` | No |

The match also runs **without** conversion, as a matcher that can only compare like with like. The lines that are
exceptions without conversion but not with it are the **false exceptions avoided**. Only the run with conversion
creates work for the AP Clerk.

**When matching runs.** Two triggers run it with no button pressed:

- **An invoice line arrives:** that line is matched straight away, both ways.
- **Goods are received:** every invoice line on that PO line is matched again. An invoice that was held as
  `NO_RECEIPT` and now matches is **released automatically**: its exception becomes APPROVED, and the decision is
  logged in `exception_actions` with the role SYSTEM and the reason. A person never has to clear an exception the
  documents already explain. Exceptions a person has already decided are never changed.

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
| Outbox and worker, not a call inside the save | Saving a request never waits on, or fails because of, the ERP | The ERP number appears a few seconds later instead of instantly |
| Idempotency key from the request record; unique constraint in the ERP | Retries by the worker, a gateway or an agent can't create a second order | One unique index; the lookup alone isn't enough under concurrency |
| Treat "no reply" as failure and retry | The caller can't tell a lost reply from a lost call; the key makes guessing unnecessary | Some retries are wasted on calls that had succeeded |
| ERP function opened to the server-side key only | The public API stays locked; only the worker can call the ERP | The worker needs a secret key, kept in `.env` or host secrets |
| Worker runs inside the app | No extra server for the demo | Pauses while the free host sleeps; production runs it as its own service |
| Convert to base units before matching | "1 BX" and "100 EA" are the same goods and money | Depends on correct packaging data; unconvertible units go to a person |
| Cumulative billed-vs-received check | Catches the same goods billed twice under different invoice numbers | Partial deliveries must be received before later invoices pass |
| Approving an exception needs a reason | Paying an invoice that failed matching is the riskiest AP decision; auditors ask why | One more field for the clerk |
| Match on arrival with triggers, re-match on receipt | Invoices and goods arrive in any order; the answer should follow the documents without anyone pressing a button | Every invoice and receipt insert does a little more work |
| Release held invoices automatically, as SYSTEM | An exception that the documents now explain shouldn't wait for a person; the release is still logged with a reason | Only `OPEN` and `HELD` exceptions are touched, so a person's decision always stands |
| Compare the paths with a simulation, same random draws on every path | There is no real call-center data. Each request draws its randomness once (fulfilment, call length, form time, error roll) and every path reuses it, so differences come from the routing alone | A simulation with stated assumptions illustrates; it doesn't prove |
| Recommend mixed: STAT by phone, the rest by form | A nurse handling a patient can phone hands-free; routine requests gain most from the form (no queue, catalog items and units) | STAT stays about 3 minutes slower to enter than by form; the simulation shows the phone queue doesn't slow it, because STAT jumps the queue |
| One setup command, safe to re-run | A stranger can go from an empty Supabase project to a working demo; re-running never wipes data | Demo data is skipped if the database already has requests |
