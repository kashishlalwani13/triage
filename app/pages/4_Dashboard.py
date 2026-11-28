"""Dashboard: what Triage does, in numbers.

Every number here comes from a saved query in sql/checks/ (run through db.check), so anyone can reproduce it with
python src/run_sql.py sql/checks/<name>.sql. The path comparison is a simulation and is labeled as one.
Each tab leads with four numbers; explanations sit behind "How this works".
"""

import streamlit as st

from db import check, setup_page
from ui import details, label

setup_page("Dashboard")


def percent(value) -> str:
    """87.5 -> '87.5%'. No value (nothing closed yet, or no requests) -> '-'."""
    return "-" if value is None or value != value else f"{float(value):g}%"


tab_invoice, tab_erp, tab_requests, tab_paths = st.tabs(
    ["Invoice control", "ERP integration", "Requests and STAT", "Phone vs form (simulated)"])

# ---------- 1. Invoice control (invoice_control.sql, exceptions_by_reason.sql) ----------
with tab_invoice:
    inv = check("invoice_control").iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Invoice lines matched", int(inv.invoice_lines))
    c2.metric("Paid without a touch", int(inv.paid_without_a_touch))
    c3.metric("False exceptions avoided", int(inv.false_exceptions_avoided),
              help="Exceptions a matcher without unit conversion would raise, that match once units are converted.")
    c4.metric("Not held for no reason", f"${inv.dollars_not_held_for_no_reason:,.2f}",
              help="Invoice value of the false exceptions avoided: goods and price were right.")
    st.markdown("**Exceptions by reason: with vs without unit conversion**")
    by_reason = check("exceptions_by_reason")
    by_reason["reason_code"] = by_reason["reason_code"].map(label)
    by_reason = by_reason.set_index("reason_code")
    by_reason.columns = ["With unit conversion", "Without unit conversion"]
    by_reason = by_reason.astype(float)   # charts need plain numbers, not exact decimals
    st.bar_chart(by_reason, stack=False, color=["#7d2a3a", "#d9b37c"], horizontal=True)
    st.caption(f"{int(inv.exceptions)} exceptions with conversion vs {int(inv.exceptions_without_conversion)} without · "
               f"{inv.exception_rate_pct or 0}% exception rate · ${inv.dollars_on_hold:,.0f} on hold · "
               f"{int(inv.released_automatically)} released automatically when goods arrived")
    details("Without conversion, an invoice in a different unit than its PO can't be compared, so it's held. The gap "
            "between the two bars for \"Unit not convertible\" is the false exceptions avoided.\n\n"
            "Source: `sql/checks/invoice_control.sql`, `exceptions_by_reason.sql`.")

# ---------- 2. ERP integration (erp_health.sql) ----------
with tab_erp:
    erp = check("erp_health").iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Requests sent to the ERP", int(erp.sent))
    c2.metric("HTTP calls (incl. retries)", int(erp.http_calls))
    c3.metric("Retries the ERP already had", int(erp.retries_erp_already_had),
              help="The first call was saved but its reply was lost; the retry carried the same idempotency key "
                   "and got the existing order back.")
    c4.metric("Duplicate ERP orders", int(erp.duplicate_erp_orders))
    st.caption(f"{int(erp.failed_calls)} failed calls retried · {int(erp.waiting)} waiting to send · "
               f"{int(erp.in_error_queue)} in the error queue · {int(erp.pos_from_requests)} POs created from requests")
    details("The mock ERP fails some calls on purpose to prove retries are safe. Every request carries an idempotency "
            "key, so a retry after a lost reply returns the existing order instead of creating a second one. Retries "
            "wait 1 s, 2 s, 4 s; what still fails goes to the error queue.\n\nSource: `sql/checks/erp_health.sql`.")

# ---------- 3. Requests, STAT audit and escalation ----------
with tab_requests:
    st.markdown("**STAT audit by unit**")
    audit = check("stat_audit_by_unit")
    for column in ("stat_pct", "not_justified_pct"):
        audit[column] = audit[column].map(percent)
    audit["flag"] = audit["flag"].map(label)
    st.dataframe(audit.rename(columns={"stat_pct": "STAT share", "reviewed": "STATs reviewed",
                                       "not_justified": "not STAT-worthy", "not_justified_pct": "not STAT-worthy %"}),
                 hide_index=True, width="stretch")
    details("STAT is never blocked. Every STAT gives a reason, and a Buyer judges it afterwards: justified, or not "
            "STAT-worthy (with a note). A unit is flagged **Review** when more than 25% of its reviewed STATs weren't "
            "STAT-worthy, once it has 5 reviews. Before that, a STAT share above 20% (from 20 requests) means "
            "\"review more of its STATs\". A flag is a prompt for a conversation, not proof of misuse; limits are "
            "design choices.\n\nSource: `sql/checks/stat_audit_by_unit.sql`.")

    left, right = st.columns(2)
    with left:
        st.markdown("**Requests by type and path** (this demo's own)")
        requests = check("dashboard_requests").rename(columns={
            "request_type": "type", "target_met_pct_of_closed": "target met % (closed)"})
        for column in ("type", "path"):
            requests[column] = requests[column].map(label)
        requests["target met % (closed)"] = requests["target met % (closed)"].map(percent)
        st.dataframe(requests, hide_index=True, width="stretch")
    with right:
        st.markdown("**Escalation pages by level**")
        pages = check("dashboard_pages")
        if pages.empty:
            st.caption("No pages yet.")
        else:
            pages["paged"] = pages["paged"].map(label)
            st.dataframe(pages.rename(columns={"last_7_days": "last 7 days"}), hide_index=True, width="stretch")

# ---------- 4. Phone vs form vs mixed, simulated (path_summary.sql, path_comparison.sql) ----------
with tab_paths:
    summary = check("path_summary")
    if summary.empty:
        st.info("Run python src/call_center_sim.py to fill this tab.", icon=":material/info:")
    else:
        st.caption(f"One simulated week, {int(summary.requests.iloc[0])} synthetic requests, the same random draws on "
                   "every path. Phone-side timings and error rates are assumptions.")
        # One card per path; the recommended one (MIXED) is tinted green by ui.py.
        what = {"CALL_CENTER": "Everything by phone", "MIXED": "STAT by phone, the rest by form · **Recommended**",
                "DIRECT": "Everything by form"}
        for column, row in zip(st.columns(len(summary)), summary.itertuples()):
            with column.container(key=f"path-{row.path}"):
                st.markdown(f"**{label(row.path)}**  \n{what[row.path]}")
                st.metric("Calls the agents take", f"{int(row.phone_calls):,}")
                st.metric("STAT: median minutes to ERP", f"{float(row.stat_median_min_to_erp):g}")
                st.metric("Item or unit entered wrongly", percent(row.item_or_unit_error_pct))

        st.markdown("**Median minutes from need to ERP, by request type**")
        paths = check("path_comparison")
        paths["path"] = paths["path"].map(label)
        paths["request_type"] = paths["request_type"].map(label)
        chart = paths.pivot(index="request_type", columns="path", values="median_min_to_erp").astype(float)
        # Columns come out alphabetically: Form (burgundy), Mixed (green, as on its card), Phone (gold).
        st.bar_chart(chart, stack=False, horizontal=True, color=["#7d2a3a", "#44583a", "#d9b37c"])

        details("**Why mixed:** a nurse handling a patient can phone a STAT hands-free; every routine request goes "
                "through the form, so it never waits in a phone queue and its item and unit come from the catalog. "
                "STAT calls already jump the queue, so in this model moving routine calls off the phone changes STAT "
                "time little; the gain is far fewer calls and far fewer entry errors.\n\n"
                "**Fair comparison:** each simulated request draws its randomness once (fulfilment time, call length, "
                "form time, error roll) and every path reuses it, so differences come only from the routing. Staffing "
                "is the same on every path. The direct path's system time is measured from this system.\n\n"
                "Source: `src/call_center_sim.py`, `sql/checks/path_summary.sql`, `path_comparison.sql`; "
                "assumptions in `config/settings.yaml`.")
        with st.expander("Full table by request type", icon=":material/table:"):
            st.dataframe(paths.rename(columns={
                "request_type": "type", "median_min_to_erp": "median min to ERP", "p90_min_to_erp": "90th pct min",
                "target_met_pct": "target met %", "item_or_unit_error_pct": "item/unit error %",
                "any_error_pct": "any error %"}), hide_index=True, width="stretch")
