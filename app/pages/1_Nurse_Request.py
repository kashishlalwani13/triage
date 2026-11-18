"""Nurse request page: a nurse (or a call-center agent on the nurse's behalf) asks for supplies.

The page only collects the request and shows what happened. Routing, approval and paging
are decided by the database triggers in sql/request_rules.sql.
"""

import uuid

import psycopg
import streamlit as st

from db import execute, query, setup_page
from ui import pill

REQUEST_TYPES = {
    "STAT": "Patient impacted, needed now. Skips approval; pages Dispatch.",
    "EMERGENCY_REPLENISHMENT": "Missed the normal par run; needed before the next one. Skips approval.",
    "REGULAR": "Normal request. Over the approval limit, a Buyer approves it.",
}
SLA_LIGHTS = {"ON_TRACK": "On track", "AT_RISK": "At risk", "BREACHED": "Breached"}

role = setup_page("Request supplies")

if role not in ("NURSE", "CALL_CENTER_AGENT"):
    st.info("Switch the sidebar role to **Nurse** or **Call-Center Agent** to submit a request.")
    st.stop()

on_behalf = role == "CALL_CENTER_AGENT"
if on_behalf:
    st.info("**Call-center mode:** you're entering this request **on behalf of** a nurse who phoned in.",
            icon=":material/support_agent:")


# ---------- 1. Who and where ----------
units = query("select unit_id, unit_code, unit_name from units order by unit_code")
unit_names = dict(zip(units.unit_id, units.unit_code + " · " + units.unit_name))

col_unit, col_name = st.columns(2)
unit_id = col_unit.selectbox("Unit", list(unit_names), format_func=unit_names.get)
nurse_name = col_name.text_input(
    "Nurse you're calling for" if on_behalf else "Your name",
    value=st.session_state.get("nurse_name", "RN Demo"),
    max_chars=40,   # visitors type this and others see it, so keep it short
)
st.session_state.nurse_name = nurse_name


# ---------- 2. What ----------
# The unit's own par-list items come first, then the rest of the catalog.
search = st.text_input("Search items (brand, manufacturer, description or category)", placeholder="e.g. glove, syringe, BD")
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
        f"{items.at[i, 'brand_name']} · {items.at[i, 'category']} · {items.at[i, 'company_name']}"
        + ("  · on your par list" if items.at[i, "par_location"] else "")
    ),
)
item = items.loc[item_id]

# Only the sizes this item really comes in (from the FDA-based conversion chart).
sizes = query(
    "select uom, base_units_per_uom from uom_conversions where item_id = %s order by base_units_per_uom",
    (int(item_id),),
)
col_qty, col_uom = st.columns(2)
quantity = col_qty.number_input("Quantity", min_value=1, value=1, step=1)
uom = col_uom.selectbox(
    "Unit of measure",
    list(sizes.uom),
    format_func=lambda u: f"{u} ({int(sizes.set_index('uom').at[u, 'base_units_per_uom']):,} each)",
)
eaches = int(quantity) * int(sizes.set_index("uom").at[uom, "base_units_per_uom"])

request_type = st.radio(
    "Request type", list(REQUEST_TYPES), captions=list(REQUEST_TYPES.values()),
    format_func=lambda t: t.replace("_", " ").title() if t != "STAT" else "STAT",
)


# ---------- 3. Before submitting: cost and par check ----------
cost = query("select request_cost(%s, %s, %s) as cost", (int(item_id), int(quantity), uom)).cost[0]
st.write(f"**{eaches:,} each** · estimated **${cost:,.2f}** · {item['item_type'].replace('_', '-').lower()} item")

# Par warning: a nudge, not a block. The nurse may have a good reason (e.g. a surge of patients).
if item["par_location"] and eaches + item["on_hand_base"] > item["par_qty_base"]:
    st.warning(
        f"Par check: {int(item['on_hand_base']):,} on hand + {eaches:,} requested = "
        f"{int(item['on_hand_base']) + eaches:,}, above the par level of {int(item['par_qty_base']):,} "
        f"at {item['par_location']}. You can still submit."
    )


# ---------- 4. Submit ----------
# Two guards against duplicates:
#  1. One idempotency key per request. Extra clicks on the same request send the same key, and the database keeps
#     one row. The key is renewed only when the nurse starts a new request, never right after a submit.
#  2. After a submit the form locks (no Submit button) until the nurse presses "New request".
# A separate check warns about an open request for the same thing from the last few minutes.
form_key = st.session_state.setdefault("form_key", str(uuid.uuid4()))


def start_new_request() -> None:
    st.session_state.form_key = str(uuid.uuid4())
    st.session_state.locked = False
    st.session_state.pop("last_key", None)


if not st.session_state.get("locked"):
    duplicate = query(
        "select * from find_duplicate_request(%s, %s, %s, %s)",
        (int(unit_id), int(item_id), uom, request_type),
    )
    confirmed = True
    if not duplicate.empty:
        d = duplicate.iloc[0]
        st.warning(
            f"Possible duplicate: request #{d.request_id} for this item ({d.quantity} {uom}, "
            f"{request_type.replace('_', ' ').title() if request_type != 'STAT' else 'STAT'}) was submitted "
            f"{d.minutes_ago} min ago from this unit and is still open ({d.status.replace('_', ' ').lower()}).",
            icon=":material/content_copy:",
        )
        confirmed = st.checkbox("This is a separate need. Submit anyway.")

    if st.button("Submit request", type="primary", disabled=not (nurse_name.strip() and confirmed)):
        try:
            execute(
                """
                insert into requests (idempotency_key, unit_id, item_id, quantity, uom, request_type, path,
                                      requested_by, entered_by_role, on_behalf_of)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (idempotency_key) do nothing
                """,
                (form_key, int(unit_id), int(item_id), int(quantity), uom, request_type,
                 "CALL_CENTER" if on_behalf else "DIRECT", nurse_name.strip(), role, on_behalf),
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
               (select note from request_events e where e.request_id = r.request_id and e.event_type = 'TRIAGED') as reason,
               (select string_agg('Level ' || p.level || ' ' || replace(p.paged_role, '_', ' '), ', ' order by p.level)
                from pages p where p.request_id = r.request_id) as paged
        from requests r where r.idempotency_key = %s
        """,
        (st.session_state.last_key,),
    )
    if not receipt.empty:
        r = receipt.iloc[0]
        with st.container(border=True):
            st.success(f"Request #{r.request_id} submitted")
            st.markdown(pill(r.request_type) + pill(r.status), unsafe_allow_html=True)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Route", r.route.replace("_", " ").title())
            c2.metric("Status", r.status.replace("_", " ").title())
            c3.metric("Paged", r.paged or "Nobody (not STAT)")
            c4.metric("ERP order", r.erp)
            st.caption(f"Why: {r.reason}")
            # Inside a self-refreshing fragment, so reload the whole page to unlock the form above.
            if st.button("New request", icon=":material/add:"):
                start_new_request()
                st.rerun(scope="app")


if "last_key" in st.session_state:
    show_receipt()


# ---------- 6. Live list for this unit ----------
st.subheader("This unit's open and recent requests")


@st.fragment(run_every=5)   # refreshes this part of the page every 5 seconds
def unit_requests(selected_unit: int) -> None:
    rows = query(
        """
        select r.request_id as "#", i.brand_name as item, r.quantity || ' ' || r.uom as qty,
               r.request_type as type, r.status, s.sla_flag, s.elapsed_min as "minutes open",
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
    rows["sla_flag"] = rows["sla_flag"].map(SLA_LIGHTS).fillna("Closed")
    rows["minutes open"] = rows["minutes open"].fillna("-")
    st.dataframe(rows.rename(columns={"sla_flag": "target"}), hide_index=True, width="stretch")
    st.caption("Updates every 5 seconds.")


unit_requests(int(unit_id))
