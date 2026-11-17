"""Supply board: Dispatch, Buyer and On-Call Admin see their work and act on it.

Which requests appear, and which buttons each one gets, come from allowed_actions() in
sql/request_actions.sql. Pressing a button calls act_on_request(), which checks the rule again.
"""

import pandas as pd
import psycopg
import streamlit as st

from db import execute, query, setup_page

BUTTONS = {
    "ACKNOWLEDGE": "👋 Acknowledge",
    "FULFILL": "✅ Delivered",
    "EXPEDITE": "🚚 Expedited with supplier",
    "APPROVE": "👍 Approve",
    "REJECT": "✋ Reject",
    "POST_REVIEW": "📝 Mark reviewed",
}
LIGHTS = {"ON_TRACK": "🟢", "AT_RISK": "🟡", "BREACHED": "🔴"}
BOARD_ROLES = ("DISPATCH", "BUYER", "ON_CALL_ADMIN")

role = setup_page("Supply board")

if role not in BOARD_ROLES:
    st.info("Switch the sidebar role to **Dispatch**, **Buyer** or **On-Call Admin** to work the board.")
    st.stop()


def do_action(request_id: int, action: str) -> None:
    """Runs before the page redraws, so the list below already shows the result."""
    try:
        execute("select act_on_request(%s, %s, %s)", (request_id, action, role))
        st.session_state.board_message = ("success", f"Request #{request_id}: {BUTTONS[action]} done.")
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
                   u.unit_code, i.brand_name, r.requested_by, r.on_behalf_of,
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

    st.subheader(f"Your queue ({len(queue)})")
    if queue.empty:
        st.write("Nothing waiting for you. 🎉")

    for _, r in queue.iterrows():
        with st.container(border=True):
            light = LIGHTS.get(r.sla_flag, "⚪")
            st.markdown(
                f"{light} **{r.request_type.replace('_', ' ')}** · #{r.request_id} · **{r.unit_code}** · "
                f"{r.brand_name} · {r.qty}"
            )
            timing = f"{r.elapsed_min} of {int(r.target_min)} min" if r.elapsed_min is not None else "closed"
            paged = f" · paged up to level {int(r.highest_page_level)}" if pd.notna(r.highest_page_level) else ""
            agent = " (entered by call center)" if r.on_behalf_of else ""
            st.caption(
                f"{r.route.replace('_', ' ').title()} · {r.status.replace('_', ' ').title()} · {timing}{paged} · "
                f"for {r.requested_by}{agent}"
            )
            actions = r.actions.split(",")
            for column, action in zip(st.columns(len(actions) + 2)[: len(actions)], actions):
                column.button(BUTTONS[action], key=f"{action}-{r.request_id}",
                              on_click=do_action, args=(int(r.request_id), action))

    st.subheader("Latest pages")
    pages = query(
        """
        select p.paged_at, p.request_id as "#", 'Level ' || p.level as level, p.paged_role as paged, p.reason
        from pages p order by p.paged_at desc limit 10
        """
    )
    st.dataframe(pages, hide_index=True, width="stretch")
    st.caption("Updates every 5 seconds. Pages are sent by the escalation clock (src/escalation_clock.py).")


board()
