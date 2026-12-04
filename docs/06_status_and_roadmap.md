# 6. Status and roadmap

Triage is being built in working pieces. Each piece is tested before the next begins, and released to the live
demo only after it's tested.

## Done

| Piece | What it delivers |
| --- | --- |
| Data foundation | 23-table schema; real FDA GUDID devices with packaging; unit-of-measure conversions; synthetic units, suppliers and par levels |
| Rule book | One configuration file for limits, targets and timings, synced into the database |
| Request triage | Routing, approval rules, STAT first page, with the reason written to history |
| Escalation | Five- and fifteen-minute ladder, run on a database schedule; on-track / at-risk / breached flags |
| Request page | Direct and call-center paths, live cost and par check, duplicate-proof submit, live unit list |
| Supply board | Role-based queues and actions, enforced in the database, with row locking |
| Hosting and security | Live demo; public database API locked; error details hidden from visitors |
| Mock ERP integration | Outbox worker sends approved requests over HTTPS with an idempotency key; retries 1 s, 2 s, 4 s; error queue; ERP number shown live. Proof run: 100 requests, 0 duplicates |
| Three-way match | Invoice, PO and receipt compared in base units; seven reason codes; cumulative over-billing check; run with and without conversion: 24 vs 39 exceptions, 15 false exceptions avoided |
| AP exceptions page | AP Clerk approves (with a reason), holds or rejects, with an audit trail |
| Automatic matching and release | Invoices matched on arrival, re-matched when goods arrive; held invoices released automatically and logged as SYSTEM |
| Request to PO | Non-stock requisitions create a PO in the mock ERP; a stream mode delivers and invoices them, so one request can be followed to its invoice |
| Dashboard | Invoice control (including the value not held for no reason), ERP integration health, requests and escalation, STAT audit by unit, simulated phone vs form vs mixed comparison; every number from a saved query |
| STAT audit | Required reason on every STAT; Buyer verdict (justified / not STAT-worthy, with a note) on the after-the-fact review; not-STAT-worthy rate and flag per unit. STAT is never blocked |
| One-command setup | `src/setup_database.py` builds a working demo from an empty Supabase project in about a minute; tested on a fresh project |

## Next

| Piece | What it would deliver |
| --- | --- |
| Package-level matching | Auto-pass a converted invoice line only when it maps to a specific package DI from GUDID, ideally scanned at receiving. Lines without one go to review. This catches a supplier shrinking the pack size at the same box price, which item-level conversion misses. Suggested by a reader. |
| Credit notes | Over-billed and price-variance invoices released automatically when the supplier's credit note arrives |
| Error-queue screen | Retry or resolve integration errors from the app instead of SQL |
| Packaging lookup | Any medical device's FDA packaging shown as a conversion chart (case, box, each) |
| Real login | Single sign-on with roles from the identity provider |

## Known limits (and what production would do)

| Limit in the prototype | Production approach |
| --- | --- |
| No login: the role is chosen in the sidebar | Single sign-on, with role taken from the identity provider, plus row-level policies per role |
| One shared demo database | Separate development and production databases |
| The app connects as the database owner | A dedicated app role with only the permissions it needs |
| Escalation checks every 10 seconds | Fine for minute-level targets; a paging service would add delivery and acknowledgment tracking |
| Synthetic prices, units and requests | Real item master, par data and transactions |
| The ERP worker runs inside the app and pauses while the free host sleeps | A separate always-on worker service, with alerting on the error queue |
| The ERP is a mock function in the same database | A real ERP's API, which must honor the idempotency key (or be reconciled after the fact) |
| Purchasing documents are synthetic, one line per PO | Real POs, receipts and invoices from the ERP and suppliers |
| The phone vs form comparison is a simulation with assumed queue and error rates | Measure the mixed setup in a pilot unit before and after |
| Conversions are keyed on item + unit, not the package DI. If the receipt and the invoice both count boxes, a pack-size change passes as a clean converted match. | Match on the package DI (GS1 barcode scanned at receiving), and route lines with no DI to review. |
