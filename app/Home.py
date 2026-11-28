"""Triage home page, laid out like an ERP launchpad. Run the app with:  streamlit run app/Home.py"""

import streamlit as st

from db import query, setup_page

setup_page("Triage")

st.markdown("# Hospital supply requests, without the phone call.")
st.markdown(
    "Nurses request supplies directly instead of phoning a supply call center. The database triages every "
    "request the moment it's saved: it **routes** it by item type, **approves** it or sends it to a Buyer, "
    "and **escalates** STAT requests from Dispatch to the Buyer to the On-Call Supply Chain Administrator "
    "if nobody acts."
)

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
    ("Request supplies", "Nurse or call-center agent submits a STAT, Emergency or Regular request.",
     "pages/1_Request_supplies.py", ":material/add_shopping_cart:"),
    ("Supply board", "Dispatch, Buyer and On-Call work their queue. Buttons follow database rules.",
     "pages/2_Supply_board.py", ":material/view_kanban:"),
    ("Invoice match", "Three-way match after unit conversion, so 1 BX and 100 EA match. AP Clerk works exceptions.",
     "pages/3_Invoice_match.py", ":material/receipt_long:"),
    ("Dashboard", "False exceptions avoided, ERP retries without duplicates, STAT audit by unit.",
     "pages/4_Dashboard.py", ":material/monitoring:"),
]
for column, (name, blurb, page, icon) in zip(st.columns(4), TILES):
    with column.container(border=True, height=190):
        st.markdown(f'<div class="tri-tile"><h4>{name}</h4><p>{blurb}</p></div>', unsafe_allow_html=True)
        st.page_link(page, label=f"Open {name.lower()}", icon=icon)

st.page_link("pages/5_Documentation.py", label="Documentation: requirements, design, testing, deployment, roadmap",
             icon=":material/description:")

# ---------- Guided tour ----------
st.markdown("### Try it in 2 minutes")
st.markdown(
    """
1. In the sidebar, choose **Nurse**. Open **Request supplies**, pick an item, choose **STAT** and submit.
   The receipt shows how the database routed it and who was paged.
2. Switch the sidebar to **Dispatch** and open **Supply board**. Your STAT request is at the top.
   Press **Acknowledge**, then **Delivered**.
3. Or leave a STAT request alone: after 5 minutes the Buyer is paged, after 15 the On-Call Admin.
   Watch **Latest pages** on the Supply board.
4. Try the same request as a **Call-Center Agent** to see the "on behalf of" path that direct requests replace.
5. Switch to **AP Clerk** and open **Invoice match**. Try **Approve payment** without a reason (refused), then with one.
6. Open **Dashboard**: false exceptions avoided, ERP retries without duplicates, and the simulated path comparison.
"""
)

st.caption("Open-source reference build and simulation, not a product in use at any hospital. Targets and limits "
           "are design choices, not hospital standards.")
