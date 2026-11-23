"""Accounts payable: invoice match results and the exceptions an AP Clerk works.

The match itself runs in the database (sql/three_way_match.sql). Which buttons appear comes from
allowed_exception_actions() in sql/ap_actions.sql, and act_on_exception() checks the rule again.
"""

import html

import psycopg
import streamlit as st

from db import execute, query, setup_page
from ui import pill

BUTTONS = {"APPROVE": "Approve payment", "HOLD": "Hold", "REJECT": "Reject"}
ICONS = {"APPROVE": ":material/paid:", "HOLD": ":material/pause_circle:", "REJECT": ":material/block:"}
REASON_LABELS = {
    "PRICE_VAR": "Price variance", "QTY_OVER_RECEIPT": "Billed over receipt", "NO_RECEIPT": "No receipt",
    "DUP_INVOICE": "Duplicate invoice", "UOM_NO_CONVERSION": "Unit can't be converted",
}

role = setup_page("Invoice match")


def run_match() -> None:
    execute("select run_three_way_match(true), run_three_way_match(false)")
    st.session_state.ap_message = ("success", "Matching re-run on every invoice line.")


def do_action(exception_id: int, action: str) -> None:
    note = st.session_state.get(f"note-{exception_id}", "")
    try:
        execute("select act_on_exception(%s, %s, %s, %s)", (exception_id, action, role, note or None))
        st.session_state.ap_message = ("success", f"Exception #{exception_id}: {BUTTONS[action].lower()} recorded.")
    except psycopg.Error as error:
        st.session_state.ap_message = ("error", error.diag.message_primary or str(error))


# ---------- The headline: what unit conversion changed ----------
summary = query(
    """
    select count(*) filter (where normalized)                                  as lines,
           count(*) filter (where normalized and not is_exception)             as auto_matched,
           count(*) filter (where normalized and is_exception)                 as exceptions_with,
           count(*) filter (where not normalized and is_exception)             as exceptions_without,
           count(*) filter (where normalized and reason_code = 'UOM_CONVERTED') as converted,
           (select coalesce(sum(amount_on_hold), 0) from exceptions where status in ('OPEN', 'HELD')) as on_hold
    from match_results
    """
).iloc[0]

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Invoice lines matched", int(summary.lines))
c2.metric("Paid without a touch", int(summary.auto_matched))
c3.metric("Exceptions (with conversion)", int(summary.exceptions_with))
c4.metric("Exceptions without conversion", int(summary.exceptions_without),
          delta=f"{int(summary.exceptions_without - summary.exceptions_with)} false", delta_color="inverse")
c5.metric("Amount on hold", f"${summary.on_hold:,.2f}")
st.caption(
    f"Unit conversion turned **{int(summary.converted)}** would-be exceptions into clean matches: invoices billed "
    "in eaches against POs in boxes or cases. Same goods, same money, so they are paid instead of held."
)

if role != "AP_CLERK":
    st.info("Switch the sidebar role to **AP Clerk** to work exceptions. Everyone can view them.",
            icon=":material/visibility:")

if "ap_message" in st.session_state:
    kind, text = st.session_state.pop("ap_message")
    (st.success if kind == "success" else st.error)(text)

tab_open, tab_done, tab_converted = st.tabs(["Exceptions to work", "Decided", "Matched after conversion"])

# ---------- Exceptions to work ----------
with tab_open:
    rows = query(
        """
        select d.*, (select string_agg(a.action, ',' order by a.action)
                     from allowed_exception_actions(d.exception_id, %s) a) as actions
        from exception_details d
        where d.status in ('OPEN', 'HELD')
        order by (d.status = 'OPEN') desc, d.amount_on_hold desc
        """,
        (role,),
    )
    if rows.empty:
        st.info("No exceptions waiting. Every invoice line is matched or decided.", icon=":material/task_alt:")
    reasons = ["All"] + sorted(rows.reason_code.unique()) if not rows.empty else ["All"]
    chosen = st.segmented_control("Reason", reasons, default="All", format_func=lambda r: REASON_LABELS.get(r, r))
    for _, r in rows.iterrows():
        if chosen not in (None, "All") and r.reason_code != chosen:
            continue
        with st.container(border=True, key=f"exc-{r.exception_id}"):
            st.markdown(
                f"{pill(r.reason_code)}{pill(r.status)} &nbsp; **Invoice {html.escape(r.invoice_number)}** · "
                f"{html.escape(r.supplier_name)} · PO {html.escape(r.po_number)} · ${r.amount_on_hold:,.2f}",
                unsafe_allow_html=True,
            )
            st.caption(f"{html.escape(r.brand_name)} · Ordered {r.ordered} · Received {r.received} · Billed {r.billed}")
            st.markdown(r.explanation)
            if r.last_note:
                st.caption(f"Last note: {r.last_note}")
            if role == "AP_CLERK" and r.actions:
                st.text_input("Reason or note (required to approve)", key=f"note-{r.exception_id}",
                              max_chars=200, placeholder="e.g. Supplier price increase confirmed by Buyer")
                actions = r.actions.split(",")
                for column, action in zip(st.columns(len(actions) + 2)[: len(actions)], actions):
                    column.button(BUTTONS[action], icon=ICONS[action], key=f"{action}-{r.exception_id}",
                                  on_click=do_action, args=(int(r.exception_id), action))

# ---------- Decided: the audit trail ----------
with tab_done:
    history = query(
        """
        select a.acted_at at time zone setting('business_hours.time_zone') as "when (hospital time)",
               a.exception_id as "#", d.invoice_number as invoice, d.reason_code as reason,
               a.action, a.actor_role as role, a.note
        from exception_actions a join exception_details d using (exception_id)
        order by a.action_id desc limit 50
        """
    )
    if history.empty:
        st.caption("No decisions yet.")
    else:
        st.dataframe(history, hide_index=True, width="stretch")

# ---------- Matched after conversion: what the old way would have held ----------
with tab_converted:
    st.caption("These invoices were billed in a different unit than the PO. After converting both to eaches they "
               "match, so they are paid. A matcher without conversion would have held every one.")
    st.dataframe(query("select * from converted_matches order by invoice_number"), hide_index=True, width="stretch")

if role == "AP_CLERK":
    st.divider()
    st.button("Re-run matching", icon=":material/sync:", on_click=run_match,
              help="Runs the three-way match on every invoice line, with and without unit conversion.")
