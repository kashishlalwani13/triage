# 1. Requirements

## The problem

In many hospitals, a nurse who needs a supply that isn't on the shelf phones a **supply call center**. An agent
then types the order into the ERP *on behalf of* the nurse. That adds a hand-off and a wait, and it creates room
for errors:

- **Urgency gets lost.** A patient-impacting (STAT) request looks the same in the queue as a routine one.
- **No one owns the clock.** If a STAT request sits unanswered, nothing escalates it automatically.
- **Units of measure don't line up.** An item ordered as "1 box" and invoiced as "10 each" raises a false
  exception in accounts payable, and a payment gets held for no real reason.

## Goal

Triage lets nurses **request supplies directly**. The system triages each request on its own: it routes it,
applies approval rules and escalates STAT requests. It also sends approved requests to the ERP without
duplicates, and matches supplier invoices after converting units of measure.

Triage is an open-source **reference build and simulation**. It is not a product in use at any hospital.

## Users and roles

| Role | What they do in Triage |
| --- | --- |
| **Nurse** | Submits a request directly from the unit |
| **Call-Center Agent** | Submits a request *on behalf of* a nurse who phoned in (the path Triage replaces) |
| **Dispatch** | Picks and delivers stock items. First to be paged for STAT (escalation level 1) |
| **Buyer** | Approves large Regular requests, expedites supplier orders, reviews STAT afterward (level 2) |
| **On-Call Supply Chain Administrator** | After-hours and final escalation (level 3) |
| **AP Clerk** | Works invoice match exceptions: approve (with a reason), hold or reject |

There is no login in the prototype. A role switcher in the sidebar sets the current role, and that role is
recorded on every action.

## Functional requirements

| # | Requirement | Status |
| --- | --- | --- |
| F1 | A nurse or agent can submit a request with item, quantity, unit of measure and urgency type | Complete |
| F2 | Three urgency types: **STAT** (patient impacted, needed now), **Emergency Replenishment** (unit missed its normal par run), **Regular** | Complete |
| F3 | Route by item type: stock item → **stock request** (pick and deliver); non-stock → **requisition** (order from supplier) | Complete |
| F4 | Regular requests over **$1,000** need Buyer approval. STAT and Emergency skip approval and are reviewed by a Buyer afterward | Complete |
| F5 | In business hours (weekdays 07:00–17:00) a STAT request pages **Dispatch**; after hours it pages the **On-Call Admin** directly | Complete |
| F6 | STAT not acknowledged in **5 min** → page the Buyer. Not resolved in **15 min** → page the On-Call Admin | Complete |
| F7 | Each open request is flagged **on track**, **at risk** (50% of target) or **breached** (100%). Targets: STAT 30 min, Emergency 2 h, Regular 24 h | Complete |
| F8 | Warn (don't block) when the quantity requested plus on hand would exceed the unit's **par level** | Complete |
| F9 | Each role sees only the actions it may take, and the database refuses anything else | Complete |
| F9a | Warn (don't block) when the same unit already has an open request for the same item, size and type from the last **30 min** | Complete |
| F10 | Send approved requests to a **mock ERP** with an idempotency key, retrying failures (1 s, 2 s, 4 s) and queuing what still fails. A retry after a lost reply must return the existing ERP record, never a second one | Complete |
| F11 | **Three-way match** invoice, PO and receipt after converting to base units, with reason codes. Billing is checked cumulatively, so the same goods billed again under a new invoice number are caught. Each invoice line is matched the moment it arrives, and re-matched when its goods are received | Complete |
| F12 | Dashboards: false exceptions avoided by unit-of-measure conversion, ERP integration health, requests by path, the STAT audit by unit (see F16), and a simulated comparison of three paths: phone only, form only, and mixed (STAT by phone, the rest by form) | Complete |
| F13 | AP Clerk approves, holds or rejects each exception. Approving needs a written reason. Every decision is logged. An exception that matches once its goods arrive is released automatically, logged as SYSTEM | Complete |
| F14 | An approved non-stock requisition creates a purchase order in the mock ERP, so a nurse's request can be followed to its PO, receipt and invoice | Complete |
| F15 | Anyone can build the whole database, with demo data, from an empty Supabase project in one command | Complete |
| F16 | **STAT audit.** STAT is never blocked, but every STAT must give a reason (patient waiting, procedure starting, code or rapid response, or other with a note). A Buyer reviews each STAT afterwards: **justified** or **not STAT-worthy** (a note is required). The dashboard flags a unit when more than 25% of its reviewed STATs weren't STAT-worthy (from 5 reviews); before that, a STAT share over 20% (from 20 requests) means "review more" | Complete |

## Non-functional requirements

| Requirement | How Triage meets it |
| --- | --- |
| **No duplicates** | Every request carries an idempotency key, unique in the database, so the same submission can't be saved twice. The form locks after a submit. A new request for the same thing as an open one from the last 30 minutes triggers a "possible duplicate" warning. The same key goes to the ERP on every retry, and the ERP's unique constraint on it means a retry can never create a second order. A reconciliation check flags any request with more than one ERP record, PO or invoice |
| **Auditability** | Every change is written to an append-only history (`request_events`) with the role that made it. Every page is logged |
| **Rules in one place** | Business rules live in the database, so the screen, tests and any future client all follow the same rules |
| **Configurable** | Limits, targets and timings are in one rule book (`config/settings.yaml`). They are design choices, not hospital standards |
| **Always-on escalation** | The escalation check runs on a schedule inside the database, not on anyone's laptop |
| **Security** | The database's public web API is locked: row-level security on every table, and API roles have no access. The one mock ERP function is opened to the server-side secret key only |
| **Honest data** | Device data is real FDA GUDID data. Everything else is synthetic and labeled that way on every page |

## Out of scope

- Bill-only items (implants billed after use)
- A real ERP. The ERP is a mock, not any real product
- Real login and single sign-on (noted as the production step in [Status and roadmap](06_status_and_roadmap.md))
