"""Accounts payable: invoice match results and the exceptions an AP Clerk works.

The match itself runs in the database (sql/three_way_match.sql). Which buttons appear comes from
allowed_exception_actions() in sql/ap_actions.sql, and act_on_exception() checks the rule again.
"""

import html

import psycopg
import streamlit as st

from db import check, execute, query, setup_page
from ui import details, label, pill

BUTTONS = {"APPROVE": "Approve payment", "HOLD": "Hold", "REJECT": "Reject"}
ICONS = {"APPROVE": ":material/paid:", "HOLD": ":material/pause_circle:", "REJECT": ":material/block:"}

role = setup_page("Invoice match")


def run_match() -> None:
    execute("select run_three_way_match(true), run_three_way_match(false)")
    st.session_state.ap_message = ("success", "Matching re-run on every invoice line.")


def do_action(exception_id: int, action: str) -> None:
    note = st.session_state.get(f"note-{exception_id}", "")
    try:
        execute("select act_on_exception(%s, %s, %s, %s)", (exception_id, action, role, note or None))
        st.session_state.ap_message = ("success", f"Exception #{exception_id}: {BUTTONS[action].lower()} recorded.")
        st.session_state.queue_version = st.session_state.get("queue_version", 0) + 1
    except psycopg.Error as error:
        st.session_state.ap_message = ("error", error.diag.message_primary or str(error))


# ---------- The headline (same saved query as the Dashboard: sql/checks/invoice_control.sql) ----------
summary = check("invoice_control").iloc[0]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Lines matched", int(summary.invoice_lines))
c2.metric("Paid without a touch", int(summary.paid_without_a_touch))
c3.metric("Exceptions", int(summary.exceptions))
c4.metric("On hold", f"${summary.dollars_on_hold:,.0f}")
st.caption(f"Unit conversion avoided **{int(summary.false_exceptions_avoided)}** false exceptions "
           f"({int(summary.exceptions_without_conversion)} without it).")
details("Each invoice line is compared with its PO and receipt **after converting all three to eaches**, so "
        "\"1 box at $50\" and \"100 each at $0.50\" match. Then: price per each within 2% of the PO, and billed "
        "eaches no more than received. What fails becomes an exception for the AP Clerk. Approving one needs a "
        "written reason; every decision is logged.")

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
    else:
        reasons = ["All"] + sorted(rows.reason_code.unique())
        chosen = st.segmented_control("Reason", reasons, default="All", format_func=label)
        if chosen not in (None, "All"):
            rows = rows[rows.reason_code == chosen].reset_index(drop=True)

        # One compact row per exception, the way an AP work queue looks. Details and buttons appear only for the
        # selected row, so the page stays one screen tall however many exceptions there are.
        table = rows[["exception_id", "reason_code", "status", "invoice_number", "supplier_name", "amount_on_hold",
                      "brand_name"]].copy()   # long item names last, so the amount is never cut off
        table["reason_code"] = table["reason_code"].map(label)
        table["status"] = table["status"].map(label)
        picked = st.dataframe(
            table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            # A new key clears the selection: after a decision, or when the reason filter changes.
            key=f"queue-{chosen}-{st.session_state.get('queue_version', 0)}",
            column_config={
                "exception_id": "#", "reason_code": "Reason", "status": "Status", "invoice_number": "Invoice",
                "supplier_name": "Supplier", "brand_name": "Item",
                "amount_on_hold": st.column_config.NumberColumn("On hold", format="dollar"),
            },
        )
        selected = [i for i in picked.selection.rows if i < len(rows)]
        r = rows.iloc[selected[0] if selected else 0]

        with st.container(border=True):
            if not selected:
                st.caption("Showing the top exception. Click a row above to pick another.")
            st.markdown(
                f"{pill(r.reason_code)}{pill(r.status)} &nbsp; **#{r.exception_id} · Invoice "
                f"{html.escape(r.invoice_number)}** · {html.escape(r.supplier_name)} · PO {html.escape(r.po_number)} · "
                f"${r.amount_on_hold:,.2f}",
                unsafe_allow_html=True,
            )
            st.caption(f"{html.escape(r.brand_name)} · Ordered {r.ordered} · Received {r.received} · Billed {r.billed}")
            st.markdown(r.explanation)
            if r.last_note:
                st.caption(f"Last note: {r.last_note}")
            if role == "AP_CLERK" and r.actions:
                st.text_input("Reason or note (required to approve)", key=f"note-{r.exception_id}",
                              max_chars=200, placeholder="e.g. Supplier price increase confirmed by Buyer")
                with st.container(horizontal=True):
                    for action in r.actions.split(","):
                        st.button(BUTTONS[action], icon=ICONS[action], key=f"{action}-{r.exception_id}",
                                  on_click=do_action, args=(int(r.exception_id), action))

# ---------- Decided: the audit trail ----------
with tab_done:
    history = query(
        """
        select to_char(a.acted_at at time zone setting('business_hours.time_zone'), 'Mon DD HH24:MI') as "when",
               a.exception_id as "#", d.invoice_number as invoice, d.reason_code as reason,
               a.action, a.actor_role as role, a.note
        from exception_actions a join exception_details d using (exception_id)
        order by a.action_id desc limit 50
        """
    )
    if history.empty:
        st.caption("No decisions yet.")
    else:
        for column in ("reason", "action", "role"):
            history[column] = history[column].map(label)
        st.dataframe(history, hide_index=True, width="stretch")

# ---------- Matched after conversion: what the old way would have held ----------
with tab_converted:
    st.caption("Billed in a different unit than the PO, matched after conversion, paid. Without conversion, each "
               "would have been held.")
    converted = query("select * from converted_matches order by invoice_number")
    st.dataframe(converted.rename(columns=label), hide_index=True, width="stretch")

if role == "AP_CLERK":
    st.divider()
    st.button("Re-run matching", icon=":material/sync:", on_click=run_match,
              help="Runs the three-way match on every invoice line, with and without unit conversion.")
