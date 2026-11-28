"""Triage home page, laid out like an ERP launchpad. Run the app with:  streamlit run app/Home.py"""

import streamlit as st

from db import query, setup_page

setup_page("Triage")

st.markdown("# Supply requests: the form for routine, the phone for STAT.")
st.caption("Requests are routed, approved and escalated by rules in the database. Invoices are matched after unit "
           "conversion, so 1 box and 100 each are the same thing.")

# ---------- Live numbers, straight from the database ----------
stats = query(
    """
    select count(*)                                                    as total,
           count(*) filter (where s.request_id is not null)            as open,
           count(*) filter (where s.request_id is not null and r.request_type = 'STAT') as stat_open,
           (select count(*) from pages)                                as pages
    from requests r left join request_sla s on s.request_id = r.request_id
    """
).iloc[0]
k1, k2, k3, k4 = st.columns(4)
k1.metric("Requests submitted", int(stats.total))
k2.metric("Open now", int(stats.open))
k3.metric("STAT open", int(stats.stat_open))
k4.metric("Escalation pages sent", int(stats.pages))

# ---------- Module tiles ----------
st.markdown("### Modules")
TILES = [
    ("Request supplies", "Nurse or call-center agent asks for supplies.",
     "pages/1_Request_supplies.py", ":material/add_shopping_cart:"),
    ("Supply board", "Dispatch, Buyer and On-Call work their queue.",
     "pages/2_Supply_board.py", ":material/view_kanban:"),
    ("Invoice match", "AP Clerk works invoice exceptions.",
     "pages/3_Invoice_match.py", ":material/receipt_long:"),
    ("Dashboard", "The results, in numbers.",
     "pages/4_Dashboard.py", ":material/monitoring:"),
]
for column, (name, blurb, page, icon) in zip(st.columns(4), TILES):
    with column.container(border=True):
        st.markdown(f'<div class="tri-tile"><div class="tri-tile-title">{name}</div><p>{blurb}</p></div>',
                    unsafe_allow_html=True)
        st.page_link(page, label=f"Open {name.lower()}", icon=icon)

st.page_link("pages/5_Documentation.py", label="Documentation: requirements, design, testing, deployment, roadmap",
             icon=":material/description:")

# ---------- Guided tour, one click away ----------
with st.expander("Try it in 2 minutes", icon=":material/play_circle:"):
    st.markdown("""
1. Sidebar → **Nurse** → **Request supplies**: pick an item, choose **STAT**, give a reason, submit.
   The receipt shows how it was routed and who was paged.
2. **Dispatch** → **Supply board**: your STAT is at the top. **Acknowledge**, then **Delivered**.
3. Or leave a STAT alone: after 5 minutes the Buyer is paged, after 15 the On-Call Admin.
4. **Call-Center Agent**: the phone path, kept for STAT when the nurse's hands are full.
5. **Buyer**: judge a STAT as **STAT justified** or **Not STAT-worthy** (needs a note).
6. **AP Clerk** → **Invoice match**: **Approve payment** without a reason is refused.
7. **Dashboard**: false exceptions avoided, ERP retries, the STAT audit, and phone vs form vs mixed.
""")

st.caption("Open-source reference build and simulation, not a product in use at any hospital. Targets and limits "
           "are design choices, not hospital standards.")
