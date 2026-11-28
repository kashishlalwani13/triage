"""Supply board: Dispatch, Buyer and On-Call Admin see their work and act on it.

Which requests appear, and which buttons each one gets, come from allowed_actions() in
sql/request_actions.sql. Pressing a button calls act_on_request(), which checks the rule again.
"""

import html

import pandas as pd
import psycopg
import streamlit as st

from db import execute, query, setup_page
from ui import details, label, minutes, pill

BUTTONS = {
    "ACKNOWLEDGE": "Acknowledge",
    "FULFILL": "Delivered",
    "EXPEDITE": "Expedited with supplier",
    "APPROVE": "Approve",
    "REJECT": "Reject",
    "POST_REVIEW": "Mark reviewed",
    "STAT_JUSTIFIED": "STAT justified",
    "STAT_NOT_JUSTIFIED": "Not STAT-worthy",
}
# Monochrome Material icons (built into Streamlit), the style enterprise software uses.
ICONS = {
    "ACKNOWLEDGE": ":material/how_to_reg:",
    "FULFILL": ":material/check_circle:",
    "EXPEDITE": ":material/local_shipping:",
    "APPROVE": ":material/thumb_up:",
    "REJECT": ":material/block:",
    "POST_REVIEW": ":material/rate_review:",
    "STAT_JUSTIFIED": ":material/verified:",
    "STAT_NOT_JUSTIFIED": ":material/report:",
}
BOARD_ROLES = ("DISPATCH", "BUYER", "ON_CALL_ADMIN")

role = setup_page("Supply board")

if role not in BOARD_ROLES:
    st.info("Switch the sidebar role to **Dispatch**, **Buyer** or **On-Call Admin** to work the board.")
    st.stop()


def do_action(request_id: int, action: str) -> None:
    """Runs before the page redraws, so the list below already shows the result."""
    try:
        note = st.session_state.get(f"review-note-{request_id}", "").strip() or None
        execute("select act_on_request(%s, %s, %s, %s)", (request_id, action, role, note))
        st.session_state.board_message = ("success", f"Request #{request_id}: {BUTTONS[action]} recorded.")
    except psycopg.Error as error:
        st.session_state.board_message = ("error", error.diag.message_primary or str(error))


@st.fragment(run_every=5)   # refreshes every 5 seconds, so new requests and pages appear on their own
def board() -> None:
    if "board_message" in st.session_state:
        kind, text = st.session_state.pop("board_message")
        (st.success if kind == "success" else st.error)(text)

    queue = query(
        """
        select * from (
            select r.request_id, r.request_type, r.status, r.route, r.quantity || ' ' || r.uom as qty,
                   u.unit_code, i.brand_name, r.requested_by, r.on_behalf_of, erp_label(r.request_id) as erp,
                   r.stat_reason, r.stat_reason_note,
                   s.sla_flag, s.elapsed_min, s.target_min, s.highest_page_level,
                   (select string_agg(a.action, ',' order by a.action)
                    from allowed_actions(r.request_id, %(role)s) a) as actions
            from requests r
            join items i on i.item_id = r.item_id
            join units u on u.unit_id = r.unit_id
            left join request_sla s on s.request_id = r.request_id
        ) q
        where actions is not null
        order by (request_type = 'STAT') desc, elapsed_min desc nulls last, request_id
        limit 30
        """,
        {"role": role},
    )

    # KPI tiles across the whole open workload (not just this role's queue).
    kpi = query(
        """
        select count(*)                                              as open,
               count(*) filter (where r.request_type = 'STAT')       as stat,
               count(*) filter (where s.sla_flag = 'AT_RISK')        as at_risk,
               count(*) filter (where s.sla_flag = 'BREACHED')       as breached,
               (select count(*) from pages where paged_at > now() - interval '24 hours') as pages_24h
        from request_sla s join requests r on r.request_id = s.request_id
        """
    ).iloc[0]
    tiles = st.columns(5)
    for tile, (name, value) in zip(tiles, [("Open requests", kpi.open), ("STAT open", kpi.stat),
                                           ("At risk", kpi.at_risk), ("Breached", kpi.breached),
                                           ("Pages, last 24 h", kpi.pages_24h)]):
        tile.metric(name, int(value))

    st.markdown(f"### Your queue · {len(queue)}")
    if queue.empty:
        st.info("No requests are waiting for your role.", icon=":material/inbox:")

    for _, r in queue.iterrows():
        # The key gives the card a CSS class, so ui.py can color its left edge by urgency.
        with st.container(border=True, key=f"card-{r.request_type}-{r.request_id}"):
            st.markdown(
                f"{pill(r.request_type)}{pill(r.status)}{pill(r.sla_flag)} &nbsp; "
                f"**#{r.request_id} · {r.unit_code}** · {html.escape(r.brand_name)} · {r.qty}",
                unsafe_allow_html=True,
            )
            timing = (f"open {minutes(r.elapsed_min)} (target {minutes(r.target_min)})"
                      if pd.notna(r.elapsed_min) else "closed")
            paged = f" · paged up to level {int(r.highest_page_level)}" if pd.notna(r.highest_page_level) else ""
            agent = " (entered by call center)" if r.on_behalf_of else ""
            st.caption(f"{label(r.route)} · {timing}{paged} · for {r.requested_by}{agent}"
                       f" · ERP: {r.erp}")
            if pd.notna(r.stat_reason):   # pandas gives NaN (which counts as true) for a missing value
                note = f" · “{html.escape(r.stat_reason_note)}”" if pd.notna(r.stat_reason_note) else ""
                st.markdown(f"**Why STAT:** {label(r.stat_reason)}{note}")
            with st.container(horizontal=True):   # buttons sit side by side at their natural width
                for action in r.actions.split(","):
                    if action == "STAT_NOT_JUSTIFIED":
                        # Needs a note, so it opens a small pop-up with the note box instead of acting at once.
                        with st.popover(BUTTONS[action], icon=ICONS[action]):
                            st.text_input("Why wasn't it STAT-worthy?", key=f"review-note-{r.request_id}",
                                          max_chars=200, placeholder="e.g. routine restock; Emergency Replenishment fits")
                            st.button("Record verdict", key=f"{action}-{r.request_id}", type="primary",
                                      on_click=do_action, args=(int(r.request_id), action))
                    else:
                        st.button(BUTTONS[action], icon=ICONS[action], key=f"{action}-{r.request_id}",
                                  on_click=do_action, args=(int(r.request_id), action))

    st.markdown("### Latest pages")
    pages = query(
        """
        select to_char(p.paged_at at time zone setting('business_hours.time_zone'), 'Mon DD HH24:MI') as "when",
               p.request_id as "#", 'Level ' || p.level as level, p.paged_role as paged, p.reason
        from pages p order by p.paged_at desc limit 10
        """
    )
    pages["paged"] = pages["paged"].map(label)
    st.dataframe(pages, hide_index=True, width="stretch")
    details("Updates every 5 seconds; times are the hospital's local time.\n\n"
            "**Escalation (STAT only):** not acknowledged by Dispatch in 5 minutes → the Buyer is paged. Not resolved "
            "in 15 minutes → the On-Call Supply Chain Administrator is paged. After hours, STAT goes straight to "
            "On-Call. A schedule inside the database (pg_cron, every 10 seconds) sends the pages, so escalation runs "
            "even when nobody has the app open.\n\n"
            "**Buttons** come from rules in the database; pressing one checks the rule again. A Buyer judges every "
            "STAT afterwards: justified, or not STAT-worthy with a note.")


board()
