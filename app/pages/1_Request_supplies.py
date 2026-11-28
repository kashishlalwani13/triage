"""Nurse request page: a nurse (or a call-center agent on the nurse's behalf) asks for supplies.

The page only collects the request and shows what happened. Routing, approval and paging
are decided by the database triggers in sql/request_rules.sql.
"""

import uuid

import pandas as pd
import psycopg
import streamlit as st

from db import execute, query, setup_page
from ui import label, minutes, pill

REQUEST_TYPES = {
    "STAT": "Patient impacted, needed now. Pages Dispatch.",
    "EMERGENCY_REPLENISHMENT": "Missed the par run; needed before the next one.",
    "REGULAR": "Normal request. Over $1,000 a Buyer approves it.",
}

# Why a STAT is urgent. Required for STAT; the Buyer's after-the-fact review judges it (sql/schema.sql has the list).
STAT_REASONS = ["PATIENT_WAITING", "PROCEDURE_STARTING", "CODE_OR_RAPID_RESPONSE", "OTHER"]

role = setup_page("Request supplies")

if role not in ("NURSE", "CALL_CENTER_AGENT"):
    st.info("Switch the sidebar role to **Nurse** or **Call-Center Agent** to submit a request.")
    st.stop()

on_behalf = role == "CALL_CENTER_AGENT"
if on_behalf:
    st.info("**Call-center mode:** entering a request **on behalf of** a nurse who phoned in. The phone stays the "
            "right path for STAT when her hands are full.", icon=":material/support_agent:")


# Sections 1-4 sit in one white card (ui.py: form-card), so the form stands apart from the page.
with st.container(key="form-card"):
    # ---------- 1. Who and where ----------
    units = query("select unit_id, unit_code, unit_name from units order by unit_code")
    unit_names = dict(zip(units.unit_id, units.unit_code + " · " + units.unit_name))

    # The unit is remembered between visits, like the name. Same pattern as the role switcher in db.py: the widget has
    # its own key, seeded from a stored value and copied back when it changes.
    st.session_state.setdefault("unit_pick", int(units.unit_id.iloc[0]))
    st.session_state._unit = st.session_state.unit_pick


    def keep_unit():
        st.session_state.unit_pick = st.session_state._unit


    col_unit, col_name = st.columns(2)
    unit_id = col_unit.selectbox("Unit", list(unit_names), format_func=unit_names.get, key="_unit", on_change=keep_unit)
    nurse_name = col_name.text_input(
        "Nurse you're calling for" if on_behalf else "Your name",
        value=st.session_state.get("nurse_name", "RN Demo"),
        max_chars=40,   # visitors type this and others see it, so keep it short
    )
    st.session_state.nurse_name = nurse_name


    # ---------- 2. What ----------
    # The unit's own par-list items come first, then the rest of the catalog.
    search = st.text_input("Search items", placeholder="glove, syringe, BD, catheter…")
    items = query(
        """
        select i.item_id, i.brand_name, i.category, i.item_type, i.company_name,
               pl.par_location, pl.par_qty_base, pl.on_hand_base
        from items i
        left join par_levels pl on pl.item_id = i.item_id and pl.unit_id = %(unit)s
        where %(search)s = ''
           or concat_ws(' ', i.brand_name, i.company_name, i.device_description, i.category) ilike %(pattern)s
        order by (pl.item_id is null), i.category, i.brand_name
        limit 100
        """,
        {"unit": int(unit_id), "search": search.strip(), "pattern": f"%{search.strip()}%"},
    )
    if items.empty:
        st.warning("No items match that search.")
        st.stop()

    items = items.set_index("item_id")
    item_id = st.selectbox(
        "Item",
        list(items.index),
        format_func=lambda i: (
            f"{items.at[i, 'brand_name']} · {label(items.at[i, 'category'])} · {items.at[i, 'company_name']}"
            + ("  · on your par list" if items.at[i, "par_location"] else "")
        ),
    )
    item = items.loc[item_id]

    # Only the sizes this item really comes in (from the FDA-based conversion chart).
    sizes = query(
        "select uom, base_units_per_uom from uom_conversions where item_id = %s order by base_units_per_uom",
        (int(item_id),),
    )
    each_per = dict(zip(sizes.uom, sizes.base_units_per_uom.astype(int)))   # e.g. {"EA": 1, "BX": 100}
    col_qty, col_uom = st.columns(2)
    quantity = col_qty.number_input("Quantity", min_value=1, value=1, step=1)
    uom = col_uom.selectbox("Unit of measure", list(each_per), format_func=lambda u: f"{u} ({each_per[u]:,} each)")
    eaches = int(quantity) * each_per[uom]


    # ---------- 3. How urgent ----------
    # No type is preselected. A preselected STAT would quietly create STAT overuse; a preselected Regular could send a
    # real emergency out as Regular. One tap on the type she means avoids both, and Submit waits for it.
    request_type = st.segmented_control("How urgent?", list(REQUEST_TYPES), format_func=label, key="request_type")
    cost = query("select request_cost(%s, %s, %s) as cost", (int(item_id), int(quantity), uom)).cost[0]
    stat_reason, stat_note = None, None

    # One panel, tinted by urgency (ui.py), holds everything that depends on the type.
    with st.container(key=f"type-{request_type or 'REGULAR'}-panel"):
        if request_type:
            st.markdown(f"{pill(request_type)} {REQUEST_TYPES[request_type]}", unsafe_allow_html=True)
        else:
            st.caption("Pick how urgent it is.")
        # STAT is never blocked, but it must say why. A Buyer reviews every STAT afterwards and judges the reason.
        if request_type == "STAT":
            col_reason, col_note = st.columns(2)
            stat_reason = col_reason.selectbox("Why is this STAT?", STAT_REASONS, format_func=label)
            stat_note = col_note.text_input("What's happening" + (" (required)" if stat_reason == "OTHER" else " (optional)"),
                                            max_chars=120, placeholder="e.g. patient in bay 4 needs it for a line change")
            stat_note = stat_note.strip() or None
        st.markdown(f"**{eaches:,} each** · estimated **${cost:,.2f}** · {item['item_type'].replace('_', '-').lower()} item")
        # Par warning: a nudge, not a block. The nurse may have a good reason (e.g. a surge of patients).
        if item["par_location"] and eaches + item["on_hand_base"] > item["par_qty_base"]:
            st.warning(f"Above par: {int(item['on_hand_base']):,} on hand + {eaches:,} = "
                       f"{int(item['on_hand_base']) + eaches:,}, par is {int(item['par_qty_base']):,} at "
                       f"{item['par_location']}. You can still submit.", icon=":material/inventory_2:")


    # ---------- 4. Submit ----------
    # Two guards against duplicates:
    #  1. One idempotency key per request. Extra clicks on the same request send the same key, and the database keeps
    #     one row. The key is renewed only when the nurse starts a new request, never right after a submit.
    #  2. After a submit the form locks (no Submit button) until the nurse presses "New request".
    # A separate check warns about an open request for the same thing from the last few minutes.
    form_key = st.session_state.setdefault("form_key", str(uuid.uuid4()))


    def start_new_request() -> None:
        """Runs as a button callback (before the page redraws), so it may also clear the urgency choice."""
        st.session_state.form_key = str(uuid.uuid4())
        st.session_state.locked = False
        st.session_state.pop("last_key", None)
        st.session_state.pop("request_type", None)   # the next request starts with no urgency chosen


    if not st.session_state.get("locked"):
        duplicate = pd.DataFrame() if not request_type else query(
            "select * from find_duplicate_request(%s, %s, %s, %s)",
            (int(unit_id), int(item_id), uom, request_type),
        )
        confirmed = True
        if not duplicate.empty:
            d = duplicate.iloc[0]
            st.warning(
                f"Possible duplicate: request #{d.request_id} for this item ({d.quantity} {uom}, "
                f"{label(request_type)}) was submitted "
                f"{d.minutes_ago} min ago from this unit and is still open ({label(d.status).lower()}).",
                icon=":material/content_copy:",
            )
            confirmed = st.checkbox("This is a separate need. Submit anyway.")

        reason_ok = stat_reason != "OTHER" or stat_note   # "Other" must say what (the database checks this too)
        ready = bool(request_type and nurse_name.strip() and confirmed and reason_ok)
        if st.button("Submit request", type="primary", icon=":material/send:", disabled=not ready):
            try:
                execute(
                    """
                    insert into requests (idempotency_key, unit_id, item_id, quantity, uom, request_type, path,
                                          requested_by, entered_by_role, on_behalf_of, stat_reason, stat_reason_note)
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    on conflict (idempotency_key) do nothing
                    """,
                    (form_key, int(unit_id), int(item_id), int(quantity), uom, request_type,
                     "CALL_CENTER" if on_behalf else "DIRECT", nurse_name.strip(), role, on_behalf,
                     stat_reason, stat_note),
                )
                st.session_state.last_key = form_key
                st.session_state.locked = True
                st.rerun()   # redraw straight away without the Submit button
            except psycopg.Error as error:
                st.error(error.diag.message_primary or str(error))


# ---------- 5. The receipt: what the database decided ----------
@st.fragment(run_every=5)   # refreshes every 5 seconds, so the ERP order number appears once the worker sends it
def show_receipt() -> None:
    receipt = query(
        """
        select r.request_id, r.request_type, r.route, r.status, erp_label(r.request_id) as erp,
               r.stat_reason, r.stat_reason_note,
               (select note from request_events e where e.request_id = r.request_id and e.event_type = 'TRIAGED') as reason,
               (select string_agg('Level ' || p.level || ' ' || replace(p.paged_role, '_', ' '), ', ' order by p.level)
                from pages p where p.request_id = r.request_id) as paged
        from requests r where r.idempotency_key = %s
        """,
        (st.session_state.last_key,),
    )
    if not receipt.empty:
        r = receipt.iloc[0]
        # The receipt is tinted by urgency, like the form panel: a STAT receipt looks like a STAT.
        with st.container(key=f"type-{r.request_type}-receipt"):
            st.markdown(f"#### :material/check_circle: Request #{r.request_id} submitted &nbsp; "
                        f"{pill(r.request_type)}{pill(r.status)}", unsafe_allow_html=True)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Route", label(r.route))
            c2.metric("Status", label(r.status))
            c3.metric("Paged", r.paged or "Nobody")
            c4.metric("ERP order", r.erp)
            why = f"**Routing:** {r.reason}"
            if pd.notna(r.stat_reason):   # pandas gives NaN (which counts as true) for a missing value
                note = f" · {r.stat_reason_note}" if pd.notna(r.stat_reason_note) else ""
                why += f"\n\n**STAT reason:** {label(r.stat_reason)}{note}. A Buyer reviews every STAT afterwards."
            with st.expander("Why the database decided this", icon=":material/info:"):
                st.markdown(why)
            # The callback resets the form first; then reload the whole page (this part refreshes on its own).
            if st.button("New request", icon=":material/add:", on_click=start_new_request):
                st.rerun(scope="app")


if "last_key" in st.session_state:
    show_receipt()


# ---------- 6. Live list for this unit ----------
st.markdown("### This unit's requests")


@st.fragment(run_every=5)   # refreshes this part of the page every 5 seconds
def unit_requests(selected_unit: int) -> None:
    rows = query(
        """
        select r.request_id as "#", i.brand_name as item, r.quantity || ' ' || r.uom as qty,
               r.request_type as type, r.status, s.sla_flag, s.elapsed_min as "open for",
               coalesce('Level ' || (select max(p.level) from pages p where p.request_id = r.request_id), '-') as paged,
               erp_label(r.request_id) as "ERP order",
               -- Stored in UTC; shown in the hospital's local time.
               to_char(r.submitted_at at time zone setting('business_hours.time_zone'), 'Mon DD HH24:MI') as submitted
        from requests r
        join items i on i.item_id = r.item_id
        left join request_sla s on s.request_id = r.request_id
        where r.unit_id = %s
        order by r.request_id desc
        limit 15
        """,
        (selected_unit,),
    )
    rows["sla_flag"] = rows["sla_flag"].map(label).replace("", "Closed")
    rows["open for"] = rows["open for"].map(minutes)
    for column in ("type", "status"):
        rows[column] = rows[column].map(label)
    st.dataframe(rows.rename(columns={"sla_flag": "target"}), hide_index=True, width="stretch")   # refreshes every 5 s


unit_requests(int(unit_id))
