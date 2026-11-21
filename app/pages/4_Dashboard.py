"""Dashboard: what Triage does, in numbers taken from the database, plus one clearly labeled what-if model.

Every number in the first three sections is computed live from the tables. The call-center model at the end uses
assumptions the viewer sets, and says so.
"""

import pandas as pd
import streamlit as st

from db import query, setup_page

role = setup_page("Dashboard")

tab_invoice, tab_erp, tab_requests, tab_model = st.tabs(
    ["Invoice control", "ERP integration", "Requests and STAT use", "Call-center what-if"])

# ---------- 1. Invoice control: false exceptions avoided ----------
with tab_invoice:
    by_reason = query(
        """
        select reason_code,
               count(*) filter (where normalized)     as "With unit conversion",
               count(*) filter (where not normalized) as "Without unit conversion"
        from match_results
        where is_exception or reason_code = 'UOM_CONVERTED'
        group by reason_code order by reason_code
        """
    )
    totals = query(
        """
        select count(*) filter (where normalized and is_exception)     as with_conv,
               count(*) filter (where not normalized and is_exception) as without_conv,
               count(*) filter (where normalized)                      as lines
        from match_results
        """
    ).iloc[0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Invoice lines matched", int(totals.lines))
    c2.metric("Exceptions with conversion", int(totals.with_conv))
    c3.metric("False exceptions avoided", int(totals.without_conv - totals.with_conv),
              help="Lines that are exceptions without unit conversion but match once units are converted.")
    st.markdown("**Exceptions by reason: with vs without unit conversion**")
    st.bar_chart(by_reason.set_index("reason_code"), stack=False, color=["#7d2a3a", "#d9b37c"], horizontal=True)
    st.caption("Without conversion, every invoice billed in a different unit than its PO can't be compared, so it is "
               "held. With conversion, those become 'matched after conversion' and are paid.")

# ---------- 2. ERP integration: retries without duplicates ----------
with tab_erp:
    erp = query(
        """
        select (select count(*) from requests where erp_status = 'SENT')                       as sent,
               (select count(*) from requests where erp_status in ('NOT_SENT', 'SENDING')
                                              and status in ('APPROVED', 'ACKNOWLEDGED', 'FULFILLED', 'EXPEDITED')) as queued,
               (select count(*) from integration_log)                                           as calls,
               (select count(*) from integration_log where not succeeded)                       as failed_calls,
               (select count(*) from integration_log where erp_already_had_it)                  as recovered,
               (select count(*) from integration_errors where resolved_at is null)              as error_queue,
               (select count(*) from (select request_id from erp_requisitions
                                      group by request_id having count(*) > 1) d)               as duplicates
        """
    ).iloc[0]
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Requests sent to the ERP", int(erp.sent))
    c2.metric("HTTP calls (incl. retries)", int(erp.calls))
    c3.metric("Failed calls, retried", int(erp.failed_calls))
    c4.metric("Retries the ERP already had", int(erp.recovered),
              help="The first call was saved but its reply was lost; the retry carried the same idempotency key "
                   "and got the existing order back instead of creating a second one.")
    c5.metric("Duplicate ERP orders", int(erp.duplicates))
    st.caption(f"Waiting to send: {int(erp.queued)} · In the error queue: {int(erp.error_queue)}. The mock ERP fails "
               "some calls on purpose to prove retries are safe.")
    st.markdown("**Latest attempts**")
    st.dataframe(query(
        """
        select l.attempted_at at time zone setting('business_hours.time_zone') as "when (hospital time)",
               l.request_id as "#", l.attempt_number as attempt, l.succeeded, l.http_status, l.erp_number,
               l.erp_already_had_it as "ERP already had it", l.error_message
        from integration_log l order by l.log_id desc limit 15
        """), hide_index=True, width="stretch")

# ---------- 3. Requests by path, and STAT overuse by unit ----------
with tab_requests:
    by_path = query(
        """
        select case r.path when 'DIRECT' then 'Direct (nurse)' else 'Call center (on behalf of)' end as path,
               count(*) as requests,
               round(percentile_cont(0.5) within group (order by extract(epoch from ack.created_at - r.submitted_at) / 60)
                     ::numeric, 1) as "median min to acknowledge",
               round(percentile_cont(0.5) within group (order by extract(epoch from done.created_at - r.submitted_at) / 60)
                     ::numeric, 1) as "median min to fulfill"
        from requests r
        left join lateral (select min(created_at) as created_at from request_events e
                           where e.request_id = r.request_id and e.event_type = 'ACKNOWLEDGED') ack on true
        left join lateral (select min(created_at) as created_at from request_events e
                           where e.request_id = r.request_id and e.event_type in ('FULFILLED', 'EXPEDITED')) done on true
        group by r.path order by r.path desc
        """
    )
    st.markdown("**Requests by path** (from this demo's own requests)")
    st.dataframe(by_path, hide_index=True, width="stretch")
    st.caption("Times start when the request is saved. On the call-center path, the nurse's time on hold and "
               "dictating happens before that, so it isn't in these numbers: see the what-if model.")

    stat_use = query(
        """
        select u.unit_code || ' · ' || u.unit_name as unit,
               count(r.request_id) as requests,
               count(r.request_id) filter (where r.request_type = 'STAT') as stat,
               round(100.0 * count(r.request_id) filter (where r.request_type = 'STAT')
                     / nullif(count(r.request_id), 0), 1) as stat_share_pct,
               setting('flags.stat_overuse_share')::numeric * 100 as limit_pct
        from units u left join requests r on r.unit_id = u.unit_id
        group by u.unit_id, u.unit_code, u.unit_name order by stat_share_pct desc nulls last
        """
    )
    stat_use["flag"] = stat_use.apply(
        lambda r: "Review STAT use" if pd.notna(r.stat_share_pct) and r.stat_share_pct > r.limit_pct else "", axis=1)
    limit = int(stat_use.limit_pct.iloc[0]) if not stat_use.empty else 20
    st.markdown(f"**STAT share by unit** (flagged above {limit}%)")
    st.dataframe(stat_use.drop(columns="limit_pct").rename(columns={"stat_share_pct": "STAT %"}),
                 hide_index=True, width="stretch")
    st.caption("If STAT is used for routine needs, real STAT requests stop standing out. A high share is a prompt "
               "for a conversation with the unit, not proof of misuse.")

# ---------- 4. Call-center what-if: assumptions the viewer sets ----------
with tab_model:
    defaults = query("select key, value from settings where key like 'call_center_model.%'")
    d = {k.split(".")[1]: float(v) for k, v in zip(defaults.key, defaults.value)}
    st.markdown("**What the phone step costs, under assumptions you set**")
    st.caption("A model for illustration, not a measurement. Change the inputs to see how the cost scales.")
    c1, c2, c3 = st.columns(3)
    per_day = c1.slider("Requests phoned in per day", 5, 200, int(d.get("requests_per_day", 40)))
    wait = c2.slider("Minutes on hold", 0, 20, int(d.get("queue_wait_min", 5)))
    entry = c3.slider("Minutes dictating while the agent types", 1, 10, int(d.get("entry_min", 3)))

    nurse_hours = per_day * 30 * (wait + entry) / 60
    agent_hours = per_day * 30 * entry / 60
    m1, m2, m3 = st.columns(3)
    m1.metric("Nurse hours on the phone, per month", f"{nurse_hours:,.0f}")
    m2.metric("Agent hours typing orders, per month", f"{agent_hours:,.0f}")
    m3.metric("Minutes before a STAT request even exists", wait + entry,
              help="On the phone path, the STAT clock in the system starts only after the agent saves the order.")
    st.caption(f"Formula: {per_day} requests × 30 days × ({wait} + {entry}) min ÷ 60 for nurses; "
               f"× {entry} min for agents. Direct requests remove both, and the request exists the moment it's sent.")
