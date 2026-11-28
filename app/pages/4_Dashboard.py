"""Dashboard: what Triage does, in numbers.

Every number here comes from a saved query in sql/checks/ (run through db.check), so anyone can reproduce it with
python src/run_sql.py sql/checks/<name>.sql. The path comparison is a simulation and is labeled as one.
"""

import streamlit as st

from db import check, setup_page
from ui import label

setup_page("Dashboard")

tab_invoice, tab_erp, tab_requests, tab_paths = st.tabs(
    ["Invoice control", "ERP integration", "Requests, STAT and escalation", "Direct vs call center (simulated)"])

# ---------- 1. Invoice control (invoice_control.sql, exceptions_by_reason.sql) ----------
with tab_invoice:
    inv = check("invoice_control").iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Invoice lines matched", int(inv.invoice_lines))
    c2.metric("Paid without a touch", int(inv.paid_without_a_touch))
    c3.metric("Exception rate", f"{inv.exception_rate_pct or 0}%")
    c4.metric("Amount on hold", f"${inv.dollars_on_hold:,.2f}")
    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Exceptions with conversion", int(inv.exceptions))
    c6.metric("Exceptions without conversion", int(inv.exceptions_without_conversion))
    c7.metric("False exceptions avoided", int(inv.false_exceptions_avoided),
              help="Exceptions without unit conversion that match once units are converted.")
    c8.metric("Not held for no reason", f"${inv.dollars_not_held_for_no_reason:,.2f}",
              help="Invoice value of the false exceptions avoided: money that would have been held although the "
                   "goods and the price were right.")
    st.markdown("**Exceptions by reason: with vs without unit conversion**")
    by_reason = check("exceptions_by_reason")
    by_reason["reason_code"] = by_reason["reason_code"].map(label)
    by_reason = by_reason.set_index("reason_code")
    by_reason.columns = ["With unit conversion", "Without unit conversion"]
    by_reason = by_reason.astype(float)   # charts need plain numbers, not exact decimals
    st.bar_chart(by_reason, stack=False, color=["#7d2a3a", "#d9b37c"], horizontal=True)
    st.caption(f"Without conversion, an invoice in a different unit than its PO can't be compared, so it's held. "
               f"{int(inv.released_automatically)} held invoices were released automatically when their goods arrived. "
               "Source: sql/checks/invoice_control.sql, exceptions_by_reason.sql.")

# ---------- 2. ERP integration (erp_health.sql) ----------
with tab_erp:
    erp = check("erp_health").iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Requests sent to the ERP", int(erp.sent))
    c2.metric("HTTP calls (incl. retries)", int(erp.http_calls))
    c3.metric("Failed calls, retried", int(erp.failed_calls))
    c4.metric("Retries the ERP already had", int(erp.retries_erp_already_had),
              help="The first call was saved but its reply was lost; the retry carried the same idempotency key "
                   "and got the existing order back instead of creating a second one.")
    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Duplicate ERP orders", int(erp.duplicate_erp_orders))
    c6.metric("Waiting to send", int(erp.waiting))
    c7.metric("In the error queue", int(erp.in_error_queue))
    c8.metric("POs created from requests", int(erp.pos_from_requests))
    st.caption("The mock ERP fails some calls on purpose to prove retries are safe. Source: sql/checks/erp_health.sql.")

# ---------- 3. Requests, STAT use and escalation ----------
def percent(value) -> str:
    """87.5 -> '87.5%'. No value (nothing closed yet, or no requests) -> '-'."""
    return "-" if value is None or value != value else f"{float(value):g}%"



with tab_requests:
    st.markdown("**Requests by type and path** (this demo's own requests)")
    requests = check("dashboard_requests").rename(columns={
        "request_type": "type", "target_met_pct_of_closed": "target met % (closed)"})
    for column in ("type", "path"):
        requests[column] = requests[column].map(label)
    requests["target met % (closed)"] = requests["target met % (closed)"].map(percent)
    st.dataframe(requests, hide_index=True, width="stretch")

    st.markdown("**Escalation pages by level**")
    pages = check("dashboard_pages")
    if pages.empty:
        st.caption("No pages yet.")
    else:
        pages["paged"] = pages["paged"].map(label)
        st.dataframe(pages.rename(columns={"last_7_days": "last 7 days"}), hide_index=True,
                     width="stretch")   # three numbers read better as a table

    st.markdown("**STAT audit by unit**")
    st.caption("STAT is never blocked. A Buyer reviews each STAT afterwards and judges the nurse's reason. A unit is "
               "flagged when more than 25% of its reviewed STATs weren't STAT-worthy (from 5 reviews). Until then, a "
               "STAT share above 20% (from 20 requests) means: review more of its STATs.")
    audit = check("stat_audit_by_unit")
    for column in ("stat_pct", "not_justified_pct"):
        audit[column] = audit[column].map(percent)
    audit["flag"] = audit["flag"].map(label)
    st.dataframe(audit.rename(columns={"stat_pct": "STAT share", "reviewed": "STATs reviewed",
                                       "not_justified": "not STAT-worthy", "not_justified_pct": "not STAT-worthy %"}),
                 hide_index=True, width="stretch")
    st.caption("A flag is a prompt for a conversation with the unit, not proof of misuse. Targets and limits are "
               "design choices. Source: dashboard_requests.sql, dashboard_pages.sql, stat_audit_by_unit.sql.")

# ---------- 4. Direct vs call center, simulated (path_comparison.sql) ----------
with tab_paths:
    st.markdown("**The same simulated week of requests, through both paths**")
    st.caption("Simulation (src/call_center_sim.py). Phone queue, call length and error rates are assumptions in "
               "config/settings.yaml; the direct path's system time is measured from this system. Each request gets "
               "the same fulfilment time on both paths, so differences come only from the phone step.")
    paths = check("path_comparison")
    if paths.empty:
        st.info("Run python src/call_center_sim.py to fill this tab.", icon=":material/info:")
    else:
        paths["path"] = paths["path"].map(label)
        paths["request_type"] = paths["request_type"].map(label)
        st.dataframe(paths.rename(columns={
            "request_type": "type", "median_min_to_erp": "median min to ERP", "p90_min_to_erp": "90th pct min",
            "target_met_pct": "target met %", "item_or_unit_error_pct": "item/unit error %",
            "any_error_pct": "any error %"}), hide_index=True, width="stretch")
        st.markdown("**Median minutes from need to ERP**")
        chart = paths.pivot(index="request_type", columns="path", values="median_min_to_erp").astype(float)
        st.bar_chart(chart, stack=False, color=["#d9b37c", "#7d2a3a"], horizontal=True)
        st.caption("Direct item and unit errors are zero because the form offers only catalog items and their real "
                   "unit sizes. Source: sql/checks/path_comparison.sql.")
