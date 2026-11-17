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
| **Re-runnable** | Each script deletes its own earlier test rows first | All |

Run any test with `python src/run_sql.py sql/tests/<file>.sql`.

## Results

Run on 2026-11-17 against the demo database. **25 of 25 checks passed** across four test suites.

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
| 5 | S: buttons Buyer sees after delivery | Post review | Post review | Pass |
| 6 | S: Buyer reviews (status unchanged) | Fulfilled | Fulfilled | Pass |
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

## Data checks

Row counts after the build (`sql/checks/row_counts.sql`), same run:

| Data | Rows | Source |
| --- | --- | --- |
| Devices (`items`) | 201 | Real FDA GUDID, via openFDA |
| Packaging levels (`item_packages`) | 288 | Real FDA GUDID |
| Unit-of-measure conversions | 565 | Built from GUDID packaging |
| Par levels | 120 | Synthetic |
| Units / suppliers | 4 / 3 | Synthetic |
| Rule book settings | 18 | Design choices |

Other checks in `sql/checks/`: settings in force, routing decisions with reasons, unit-of-measure examples, and
the escalation job's recent runs (`cron_runs.sql`).

## Also verified

- **Scheduled escalation:** `cron_runs.sql` showed the job running every 10 seconds with status *succeeded*.
- **Database lock:** `security.sql` showed row-level security on for all 22 tables and no read access for the
  public API role.

## Not yet tested (because not yet built)

Mock ERP integration (idempotency, retries, error queue) and the three-way match will each get the same style of
expected-vs-actual test when they're built.
