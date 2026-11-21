# 3. User guide

Live demo: **https://triage-demo.streamlit.app**

There is no login. Pick who you are acting as in the **sidebar** ("Acting as"). The header shows the current role,
and every action is recorded with it. All data except FDA device details is simulated.

## Pages

| Page | Who uses it | What it's for |
| --- | --- | --- |
| **Home** | Anyone | Live counts, modules, and a 2-minute tour |
| **Nurse Request** | Nurse, Call-Center Agent | Submit a request and watch your unit's requests update live |
| **Board** | Dispatch, Buyer, On-Call Admin | Your work queue, with the actions you're allowed to take |
| **Invoice match** | AP Clerk (anyone can view) | Three-way match results and the exceptions to approve, hold or reject |
| **Dashboard** | Anyone | Invoice control, ERP integration health, STAT use by unit, and a call-center what-if model |
| **Documentation** | Anyone | This documentation |

## As a Nurse: submit a request

1. Sidebar → **Nurse**. Open **Nurse Request**.
2. Choose your **unit** and type your name.
3. **Search** for an item (for example *glove*, *syringe*, or a manufacturer). Items on your unit's par list come
   first and are marked "on your par list".
4. Enter a **quantity** and choose the **unit of measure**. Only the sizes the item really comes in are listed,
   each showing how many "each" it holds (from FDA packaging data).
5. Choose the **request type**:
   - **STAT**: a patient is affected and needs it now. Skips approval and pages someone straight away.
   - **Emergency Replenishment**: the unit missed its normal restock and needs it before the next one.
   - **Regular**: a normal request. Over $1,000, a Buyer must approve it.
6. Check the **estimated cost** and the **par check**. A yellow warning means you'd go over the par level. You can
   still submit; it's a nudge, not a block.
7. Press **Submit request**. The receipt shows:
   - **Route**: Stock Request (picked from the storeroom) or Requisition (ordered from a supplier)
   - **Status**: Approved or Pending Approval
   - **Paged**: who was alerted, for STAT
   - **ERP order**: "Queued" at first, then the mock ERP's order number (for example REQ-000120) once the
     integration has sent it, usually within seconds. "After approval" means it waits for a Buyer first
   - **Why**: the system's reason, in plain words
8. The **live list** below refreshes every 5 seconds: status, minutes open, highest page level, and a traffic
   flag against the target: On track, At risk or Breached.

After you submit, the form **locks**: extra clicks can't create extra requests. Press **New request** to start another.

If your unit already has an **open** request for the same item, size and type from the last 30 minutes, you'll see a
**possible duplicate** warning with its number. If it's a genuinely separate need, tick *Submit anyway*.

## As a Call-Center Agent: the old path

Sidebar → **Call-Center Agent**. The same form appears in **call-center mode**: you enter the request *on behalf
of* the nurse who phoned. It's recorded as the call-center path, so the two paths can be compared.

## As Dispatch, Buyer or On-Call Admin: work the board

Open **Board**. At the top are five live numbers: open requests, STAT open, at risk, breached, and pages
in the last 24 hours. Below is **your queue**: only requests where your role has something to do, STAT first.
Each card shows urgency, status and target, with a colored edge (burgundy = STAT, gold = Emergency).

| Button | Who sees it | When | Result |
| --- | --- | --- | --- |
| Acknowledge | Dispatch (stock requests); Buyer and On-Call (STAT) | Approved | Acknowledged. Stops the 5-minute Buyer page |
| Delivered | Dispatch (stock requests); On-Call (STAT stock) | Approved or acknowledged | Fulfilled. Closes the request |
| Expedited with supplier | Buyer (STAT and Emergency requisitions); On-Call (STAT requisitions) | Approved or acknowledged | Expedited. Closes the request |
| Approve / Reject | Buyer | Pending approval | Approved (goes to the queue) or Rejected |
| Mark reviewed | Buyer | Any STAT or Emergency request, once | Logs the after-the-fact review; status unchanged |

If a button is pressed that the rules don't allow (for example, two people act at once), the database refuses
and the board explains why.

**Latest pages**, at the bottom, lists each escalation page: when, which request, level, who, and why. Each
card also shows the request's **ERP** status.

## As an AP Clerk: work invoice exceptions

Open **Invoice match**. The tiles at the top show how many invoice lines were matched, how many were paid without
a touch, the exceptions with unit conversion next to the exceptions there would be without it, and the amount on
hold.

- **Exceptions to work**: one card per exception, with what was ordered, received and billed, and a plain-English
  explanation (for example "Price per each is $0.54 vs $0.50 on the PO (8.0%; the tolerance is 2%)"). Filter by
  reason at the top.
- Switch the sidebar to **AP Clerk** to act. **Approve payment** needs a reason in the note box: paying an invoice
  that failed matching is the riskiest decision, so the database refuses an approval without one. **Hold** waits,
  for example for a credit note. **Reject** sends it back.
- **Decided**: every decision, with role and note (the audit trail).
- **Matched after conversion**: invoices billed in a different unit than the PO that match once both are in
  eaches. A matcher without conversion would have held each one.

| Reason | Meaning |
| --- | --- |
| Price variance | Price per each is more than 2% away from the PO |
| Billed over receipt | This invoice plus earlier ones on the same PO line bill more than was received |
| No receipt | Billed before anything was received |
| Duplicate invoice | The supplier sent this invoice number before |
| Unit not convertible | Billed in a unit the item has no conversion for |

## Dashboard

Four tabs. The first three are computed live from the database:

- **Invoice control**: exceptions by reason, with vs without unit conversion, and the false exceptions avoided.
- **ERP integration**: requests sent, calls made including retries, failed calls, retries where the ERP already
  had the order, and duplicate ERP orders (expected: zero). The latest attempts are listed.
- **Requests and STAT use**: requests by path (direct vs call center) with median time to acknowledge and fulfill,
  and the STAT share by unit, flagged above 20%.
- **Call-center what-if**: a model, not a measurement. Set requests per day, minutes on hold and minutes dictating,
  and it shows the nurse and agent hours the phone step costs per month.

## Guided demo (2 minutes)

1. **Nurse** → Nurse Request → any item → **STAT** → Submit. Note who was paged.
2. **Dispatch** → Board. The STAT request is at the top. Press **Acknowledge**, then **Delivered**.
3. **Buyer** → Board. The same request now offers **Mark reviewed**: STAT skipped approval, so a Buyer
   reviews it afterward.
4. **Nurse** → submit a **Regular** request for a whole case of an expensive non-stock item. It's over $1,000, so
   it goes to **Pending approval**.
5. **Buyer** → **Approve** it.
6. Submit another STAT and leave it alone. After 5 minutes the Buyer is paged, after 15 the On-Call Admin. Watch
   **Latest pages**. (The escalation check runs on a schedule in the database, around the clock.)
7. Switch to **Call-Center Agent** and submit the same request: it's recorded "on behalf of" the nurse.
8. Back on your receipt, watch **ERP order** change from Queued to an order number.
9. **AP Clerk** → Invoice match. Try **Approve payment** without a reason (refused), then with one. Open
   **Matched after conversion** to see what unit conversion saved.
10. **Dashboard** → move the sliders on **Call-center what-if**.

## Good to know

- **Business hours** are weekdays 07:00–17:00, US Central time. After hours, a STAT request pages the On-Call
  Admin directly.
- **Targets and limits** (30 min / 2 h / 24 h, $1,000, 5 and 15 minutes) are design choices for this demo, not
  hospital standards.
- The demo database is shared: other visitors' requests appear too.
