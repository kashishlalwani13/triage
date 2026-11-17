# 6. Status and roadmap

Triage is being built in working pieces. Each piece is tested before the next begins, and released to the live
demo only after it's tested.

## Done

| Piece | What it delivers |
| --- | --- |
| Data foundation | 22-table schema; real FDA GUDID devices with packaging; unit-of-measure conversions; synthetic units, suppliers and par levels |
| Rule book | One configuration file for limits, targets and timings, synced into the database |
| Request triage | Routing, approval rules, STAT first page, with the reason written to history |
| Escalation | Five- and fifteen-minute ladder, run on a database schedule; on-track / at-risk / breached flags |
| Request page | Direct and call-center paths, live cost and par check, duplicate-proof submit, live unit list |
| Supply board | Role-based queues and actions, enforced in the database, with row locking |
| Hosting and security | Live demo; public database API locked; error details hidden from visitors |

## Next

| Piece | What it will deliver |
| --- | --- |
| **Mock ERP integration** | Approved requests sent over a real HTTP call to a mock ERP. Same key twice returns the existing record. Configurable failure rate (15%) to prove retries (1 s, 2 s, 4 s), then an error queue. Status flows back to the nurse live |
| **UOM-aware three-way match** | Invoice, PO and receipt converted to base units before comparing. Price tolerance 2%; billed ≤ received. Reason codes: `UOM_CONVERTED`, `UOM_NO_CONVERSION`, `PRICE_VAR`, `QTY_OVER_RECEIPT`, `NO_RECEIPT`, `DUP_INVOICE` |
| **AP exceptions page** | AP Clerk approves, holds or rejects exceptions, with history |
| **Dashboards** | Direct vs call-center path; false exceptions avoided by unit conversion (match run with and without conversion); STAT overuse by unit |
| **Results write-up** | Numbers taken only from running the system |

## Known limits (and what production would do)

| Limit in the prototype | Production approach |
| --- | --- |
| No login: the role is chosen in the sidebar | Single sign-on, with role taken from the identity provider, plus row-level policies per role |
| One shared demo database | Separate development and production databases |
| The app connects as the database owner | A dedicated app role with only the permissions it needs |
| Escalation checks every 10 seconds | Fine for minute-level targets; a paging service would add delivery and acknowledgment tracking |
| Synthetic prices, units and requests | Real item master, par data and transactions |
