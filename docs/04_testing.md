# 4. Testing

## Approach

The business rules live in the database, so the tests are SQL scripts that run against the database itself. Each
one sets up its own data, runs the rules, and shows **expected next to actual**, so anyone can read the result
without knowing the code.

| Technique | What it means | Used for |
| --- | --- | --- |
| **Expected vs actual** | Each test row states what should happen and what did, marked Pass or Fail | Permissions and actions |
| **Time travel** | Requests are created "as if" submitted 2, 6, 16 or 20 minutes ago, so a 15-minute rule is tested in a second | Escalation |
| **Fixed moments** | Requests stamped at a known weekday morning or Saturday night, to test business hours | Routing and paging |
| **Negative test** | Try something that must be refused, and pass only if the database refuses it | Dispatch trying to approve |
| **Leaves no trace** | `run_sql.py` rolls back every file in `sql/tests/` after printing its result, so tests never leave rows in the database | All |
| **Forced outcomes** | A test-only switch makes the mock ERP fail, answer slowly or succeed on demand | ERP integration |
| **Real path, real numbers** | 100 synthetic requests sent through the real HTTP call, then counted with SQL | ERP integration |
| **Planted situations** | Synthetic invoices built to show known problems; the matcher must find them from the documents alone | Three-way match |
| **Same random draws** | Each simulated request draws its randomness once (fulfilment, call length, form time, error roll) and every path reuses it, so differences come only from the routing | Path simulation |
| **Fresh database** | The one-command setup run against a brand-new, empty Supabase project, then every test run there | Setup |

Run any test with `python src/run_sql.py sql/tests/<file>.sql`.

## Results

Run between 2026-11-17 and 2026-11-22. **65 of 65 checks passed** across eight test suites (the STAT audit suite, 12 checks, added on 2026-11-27), first against the demo
database and then, on 2026-11-22, against a brand-new Supabase project built with `src/setup_database.py`.

### Request rules: routing, approval, first page (`test_request_rules.sql`)

| Test | Setup | Route | Status | Page | Expected | Result |
| --- | --- | --- | --- | --- | --- | --- |
| A | Regular, stock item, 2 EA ($0.23), weekday 09:00 | Stock request | Approved | none | Stock, approved, no page | Pass |
| B | Regular, non-stock, 1 CS ($6,058.40) | Requisition | Pending approval | none | Over $1,000 → Buyer approval | Pass |
| C | STAT, stock, weekday 10:00 | Stock request | Approved | L1 Dispatch | Business hours → Dispatch | Pass |
| D | STAT, stock, Saturday 22:00 | Stock request | Approved | L3 On-Call Admin | After hours → On-Call directly | Pass |

Test B also shows the unit-of-measure conversion at work: one case is converted to base units before pricing.

### Escalation ladder (`test_escalation.sql`)

| Test | Submitted | State | Pages sent | Expected | Target flag | Result |
| --- | --- | --- | --- | --- | --- | --- |
| E | 2 min ago | Approved | L1 | L1 | On track | Pass |
| F | 6 min ago | Approved | L1, L2 | L1, L2 | On track | Pass |
| G | 16 min ago | Approved | L1, L2, L3 | L1, L2, L3 | At risk | Pass |
| H | 16 min ago | Acknowledged | L1, L3 | L1, L3 | At risk | Pass |
| I | 20 min ago | Fulfilled | L1 | L1 | (closed) | Pass |

Test H proves acknowledged and resolved are separate timers: someone responded, so the Buyer page was skipped, but
the request still wasn't resolved after 15 minutes, so the On-Call Admin was paged. Test I proves closed requests
never escalate. G and H show "at risk" because 16 minutes is past half of the 30-minute STAT target.

### Who may do what (`test_request_actions.sql`)

S is a STAT stock request; R is a Regular non-stock request over the approval limit.

| Step | Check | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| 1 | S: buttons a Nurse sees | none | none | Pass |
| 2 | S: buttons Dispatch sees | Acknowledge, Fulfill | Acknowledge, Fulfill | Pass |
| 3 | S: Dispatch acknowledges | Acknowledged | Acknowledged | Pass |
| 4 | S: Dispatch delivers | Fulfilled | Fulfilled | Pass |
| 5 | S: buttons Buyer sees after delivery | STAT justified, Not STAT-worthy | STAT justified, Not STAT-worthy | Pass |
| 6 | S: Buyer reviews: STAT justified (status unchanged) | Fulfilled | Fulfilled | Pass |
| 7 | S: buttons Buyer sees after review | none | none | Pass |
| 8 | R: buttons Buyer sees | Approve, Reject | Approve, Reject | Pass |
| 9 | R: Dispatch tries to approve | refused | refused | Pass |
| 10 | R: Buyer approves | Approved | Approved | Pass |

Step 9 is the important one: the database refuses an action the screen would never offer, proving the rules hold
even if someone bypasses the screen.

### Possible-duplicate check (`test_duplicate_check.sql`)

One open Regular request (ICU, 2 EA) is created, then the check is asked about similar requests.

| Step | Check | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| 1 | Same unit, item, size and type | found | found | Pass |
| 2 | Different size (BX instead of EA) | none | none | Pass |
| 3 | Different type (STAT instead of Regular) | none | none | Pass |
| 4 | Different unit | none | none | Pass |
| 5 | Same request, but 31 min old (outside the 30-min window) | none | none | Pass |
| 6 | Same request, but already delivered | none | none | Pass |

This test was added after a manual test found a gap: clicking Submit again after the page reset created a second
request, because each new form gets a new idempotency key. The fix was two guards (the form locks after submit,
and this possible-duplicate warning). Finding a gap by testing, fixing it, and adding a test for it is the loop
every piece follows.

### Mock ERP (`test_mock_erp.sql`)

| Step | Check | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| 1 | New key: a new ERP record is created | created | created | Pass |
| 2 | Same key again: the same ERP number comes back | same number | same number | Pass |
| 3 | ERP unavailable: error raised | error | error | Pass |
| 4 | ERP unavailable: nothing saved | 0 records | 0 records | Pass |
| 5 | Retry after a lost reply: existing record returned | already existed | already existed | Pass |
| 6 | Ticket numbers used twice: one record each | 0 duplicates | 0 duplicates | Pass |

### ERP integration proof run (`src/integration_proof.py`)

100 synthetic Regular requests were sent through the real worker and HTTP path, with the mock ERP failing on
purpose, then counted. The requests were removed afterwards.

| Measure | Result |
| --- | --- |
| Requests sent to the ERP | 100 of 100 |
| HTTP calls (first tries + retries) | 105 |
| Calls with no reply within 2 s | 5 |
| Retries where the ERP already had the record | 3 |
| Moved to the error queue | 0 |
| **Requests with more than one ERP record** | **0** |

`sql/checks/erp_reconciliation.sql` found no request with more than one ERP record, PO or invoice.

**What the run revealed.** At a 10% failure rate, the worker saw no "unavailable" errors at all. A probe
(`src/erp_probe.py`) showed a forced failure took about twice as long as a success, and Supabase's Postgres logs
showed one HTTP request from the worker arriving as six failed attempts: the API gateway retried failed calls before
answering, so most failures never reached the worker. Of the 5 timeouts, 3 were slow replies where the ERP had
saved the order (the retry got it back). The other 2 most likely came from those gateway retries running past the
2-second wait, with nothing saved, so the retry created the order once. No duplicates either way. On the first
request of an earlier run, the retry arrived while the first save was still finishing: the lookup missed it, the
unique constraint rejected the second insert, and the existing order (REQ-000003) came back. That's why order
number REQ-000004 was skipped.

### Three-way match (`test_three_way_match.sql`)

Eleven hand-built invoice lines on one real boxed item (PO: 2 BX), each checked with and without unit conversion.
No match is run by hand: every result comes from the triggers that match an invoice line when it arrives and again
when goods are received.

| Step | Case | With conversion | Without | Result |
| --- | --- | --- | --- | --- |
| 1 | Billed exactly as ordered | MATCHED | MATCHED | Pass |
| 2 | Billed in eaches: same goods, same money | UOM_CONVERTED | UOM_NO_CONVERSION | Pass |
| 3 | Price 5% over the PO | PRICE_VAR | PRICE_VAR | Pass |
| 4 | Price 1% over (within the 2% tolerance) | MATCHED | MATCHED | Pass |
| 5 | Billed 2 BX, dock received 1 BX | QTY_OVER_RECEIPT | QTY_OVER_RECEIPT | Pass |
| 6 | Billed before anything was received | NO_RECEIPT | NO_RECEIPT | Pass |
| 7 | Same invoice number sent twice | DUP_INVOICE | DUP_INVOICE | Pass |
| 8 | Billed in DZ, a unit with no conversion | UOM_NO_CONVERSION | UOM_NO_CONVERSION | Pass |
| 9 | Dock counted in eaches, billed in boxes | MATCHED | UOM_NO_CONVERSION | Pass |
| 10 | Same goods billed again, new invoice number | QTY_OVER_RECEIPT | QTY_OVER_RECEIPT | Pass |
| 11 | Invoice arrives before the goods, then the goods arrive | MATCHED | MATCHED | Pass |
| 12 | Case 11's exception: held as no receipt, then released | HELD: NO_RECEIPT → APPROVED by SYSTEM | | Pass |

Case 10 was added after spotting a gap: the per-line check would have paid the same goods twice if a supplier's
system re-billed them under a new invoice number. The over-receipt check now counts everything already billed on
the PO line. Cases 11 and 12 prove the order of documents doesn't matter: an invoice that arrives first is held,
and released by the system, with a logged reason, the moment the goods are received.

### STAT audit (`test_stat_audit.sql`)

STAT is never blocked for being STAT, but it must say why, and a Buyer judges the reason afterwards. A and B are
STATs with a reason.

| Step | Check | Expected | Result |
| --- | --- | --- | --- |
| 1 | STAT with no reason | refused | Pass |
| 2 | STAT, reason Other, blank note | refused | Pass |
| 3 | Regular with a STAT reason | refused | Pass |
| 4 | STAT, reason Other, with a note | accepted | Pass |
| 5 | STAT, reason Patient waiting | accepted | Pass |
| 6 | Second STAT, reason Procedure starting | accepted | Pass |
| 7 | A: verdict buttons a Buyer sees | STAT justified, Not STAT-worthy | Pass |
| 8 | A: verdict buttons Dispatch sees | none | Pass |
| 9 | A: Not STAT-worthy with no note | refused | Pass |
| 10 | A: Not STAT-worthy with a note (status unchanged) | Approved | Pass |
| 11 | A: verdict buttons after the verdict | none | Pass |
| 12 | B: STAT justified, recorded in the history | STAT_JUSTIFIED | Pass |

Step 2 caught a real bug while building: "Other" with an empty note was first accepted, because in SQL a check on a
missing (NULL) value comes out unknown, and a check constraint lets unknown through. The fix counts an empty note as
zero characters.

### AP Clerk rules (`test_ap_actions.sql`)

One invoice billed 5% over its PO price, so the matcher files a PRICE_VAR exception, then walked through the rules.

| Step | Check | Expected | Result |
| --- | --- | --- | --- |
| 1 | Exception filed by the matcher | OPEN: PRICE_VAR | Pass |
| 2 | Buttons the AP Clerk sees | Approve, Hold, Reject | Pass |
| 3 | Buttons a Nurse sees | none | Pass |
| 4 | Nurse calls the approve function directly | refused | Pass |
| 5 | AP Clerk approves without a reason | refused | Pass |
| 6 | AP Clerk holds it | HELD | Pass |
| 7 | Buttons on a held exception | Approve, Reject | Pass |
| 8 | AP Clerk approves with a reason | APPROVED | Pass |
| 9 | Buttons after approval | none | Pass |
| 10 | Audit trail | HOLD by AP_CLERK, APPROVE by AP_CLERK | Pass |

### Three-way match on synthetic purchasing data (`sql/checks/match_summary.sql`)

`src/simulate_procurement.py` created 60 synthetic purchase orders (64 invoices) for real FDA devices in boxes or
cases, with a fixed seed. Each invoice was built to show one situation, which the matcher never sees.

| Reason | Planted | With conversion | Without conversion |
| --- | --- | --- | --- |
| MATCHED | 21 clean + 4 first copies of duplicates | 25 | 25 |
| UOM_CONVERTED | 15 billed in eaches | 15 | 0 |
| UOM_NO_CONVERSION | 3 billed in DZ | 3 | 18 |
| PRICE_VAR | 6 | 6 | 6 |
| QTY_OVER_RECEIPT | 6 | 6 | 6 |
| NO_RECEIPT | 5 | 5 | 5 |
| DUP_INVOICE | 4 | 4 | 4 |
| **Exceptions** | | **24** | **39** |

Every planted situation was found. Unit conversion avoided **15 false exceptions**: invoices that would have been
held only because the supplier billed in eaches against a PO in boxes or cases. Their invoice value, money that
would have been held although the goods and price were right, was **$7,588.85**. The fresh project built on
2026-11-22 produced exactly the same numbers, because the simulator uses a fixed seed.

### Phone vs form vs mixed, simulated (`sql/checks/path_summary.sql`, `path_comparison.sql`)

`src/call_center_sim.py` simulated one week of synthetic requests (120 a day, fixed seed) and sent each one through
three paths: everything by phone, everything by form, and mixed (STAT by phone, the rest by form). The phone has a
queue (3 agents in business hours, 1 after hours, STAT answered first), a 3–6 minute call and small entry-error
rates, all assumptions in `config/settings.yaml`. The form's time in the system is measured from this system's own
integration log. Each request draws its randomness once and every path reuses it; staffing is the same on every
path. Run on 2026-11-27 on a fresh project. The form times include this system's measured send time, so another
database can differ slightly: the live demo shows 1.5 min where this run shows 1.6.

| Path | Calls agents take | STAT median min to ERP | STAT 90th pct | Target met | Item or unit error |
| --- | --- | --- | --- | --- | --- |
| Phone only | 840 | 4.5 | 5.8 | 99.6% | 4.8% |
| Mixed | 116 | 4.5 | 5.7 | 99.8% | 0.6% |
| Form only | 0 | 1.6 | 2.0 | 100.0% | 0.0% |

| Type | Path | Requests | Median min to ERP | Target met | Item or unit error | Any error |
| --- | --- | --- | --- | --- | --- | --- |
| STAT | Phone | 116 | 4.5 | 97.4% | 4.3% | 5.2% |
| STAT | Mixed | 116 | 4.5 | 98.3% | 4.3% | 5.2% |
| STAT | Form | 116 | 1.6 | 100.0% | 0.0% | 1.7% |
| Emergency | Phone | 213 | 4.6 | 100.0% | 6.6% | 7.5% |
| Emergency | Mixed / Form | 213 | 1.5 | 100.0% | 0.0% | 0.5% |
| Regular | Phone | 511 | 4.7 | 100.0% | 4.1% | 5.3% |
| Regular | Mixed / Form | 511 | 1.6 | 100.0% | 0.0% | 0.6% |

The honest reading:
- **Mixed removes 86% of calls and almost all item and unit errors,** because routine requests come from the catalog.
- **It does not make STAT faster.** STAT calls already jump the queue, so emptying the line barely changes their
  wait. The case for keeping STAT on the phone is that a nurse handling a patient can call hands-free, not speed.
- A few minutes rarely changes whether a target is met; accuracy is the bigger difference.
- This is a simulation with stated assumptions, not a measurement.

## Data checks

Row counts on the fresh project right after `src/setup_database.py` (`sql/checks/row_counts.sql`), 2026-11-22:

| Data | Rows | Source |
| --- | --- | --- |
| Devices (`items`) | 201 | Real FDA GUDID, via openFDA |
| Packaging levels (`item_packages`) | 288 | Real FDA GUDID |
| Unit-of-measure conversions | 565 | Built from GUDID packaging |
| Par levels | 120 | Synthetic |
| Units / suppliers | 4 / 3 | Synthetic |
| Rule book settings | 47 | Design choices |
| Purchase orders / receipts / invoices | 60 / 55 / 64 | Synthetic |
| Match results (both ways) / exceptions | 128 / 24 | From the matcher |
| Path simulation rows | 1,680 (840 requests × 2 paths) | Synthetic |

Other checks in `sql/checks/`: settings in force, routing decisions with reasons, unit-of-measure examples, and
the escalation job's recent runs (`cron_runs.sql`).

## Also verified

- **Scheduled escalation:** `cron_runs.sql` showed the job running every 10 seconds with status *succeeded*.
- **Database lock:** `sql/checks/security_lock.sql` showed row-level security on for all 23 tables and no read
  access for the public API role, on both the demo and the fresh project. On 2026-11-27 the check was extended to
  functions and caught one: `review_actions()` (added in v1.1) was callable by the public role, because Supabase
  grants new functions to it. Harmless (it returns a fixed list), now revoked, and every new function revokes its own.
- **One-command setup:** `src/setup_database.py` built the fresh project in 67 seconds, all 17 steps, and every
  test suite then passed there.
- **End to end:** with `simulate_procurement.py --stream`, POs created from nurses' requests (PO-0000xx) were
  delivered and invoiced, matched on arrival, and late deliveries released held invoices automatically.
  `erp_reconciliation.sql` still found no request with more than one ERP record, PO or invoice.
- **Pages:** every page renders without errors in Streamlit's test runner.
