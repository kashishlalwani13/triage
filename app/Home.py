"""Triage home page. Run the app with:  streamlit run app/Home.py"""

import streamlit as st

from db import setup_page

setup_page("Triage")

st.markdown(
    """
**Hospital supply requests and invoice control, without the phone call.**

Nurses request supplies directly instead of phoning a supply call center. Every request is triaged by the
database the moment it's saved:

- **Routed** by item type: stock items are picked by Dispatch; non-stock items become requisitions for a supplier.
- **Approved** automatically, unless it's a Regular request over the limit (the Buyer approves those).
- **Escalated** if it's STAT and nobody acts: Dispatch → Buyer → On-Call Supply Chain Administrator.

Pick a role in the sidebar, then open a page.
"""
)

st.subheader("Try it in 2 minutes")
st.markdown(
    """
1. In the sidebar, choose **Nurse**. Open **Nurse Request**, pick an item, choose **STAT** and submit.
   The receipt shows how the database routed it and who was paged.
2. Switch the sidebar to **Dispatch** and open **Board**. Your STAT request is at the top.
   Press **Acknowledge**, then **Delivered**.
3. Leave a STAT request alone instead: after 5 minutes the Buyer is paged, after 15 the On-Call Admin.
   Watch **Latest pages** on the Board.
4. Try the same request as a **Call-Center Agent** to see the "on behalf of" path the direct path replaces.
"""
)

with st.container(border=True):
    st.markdown(
        """
**Prototype status**

✅ **Built:** direct requests, routing (stock vs non-stock), approval rules, STAT escalation ladder
running on a database schedule, role-based board with rules enforced in the database, live auto-refresh.

🔧 **In progress:** integration with a mock ERP (no duplicates, retries on failure), UOM-aware three-way
invoice matching, and dashboards comparing the direct path with the call-center path.
"""
    )

st.info(
    "This is an open-source simulation. Device data comes from the FDA's public GUDID database; "
    "everything else is synthetic. The ERP is a mock, not a real system. "
    "Targets and limits are design choices, not hospital standards."
)
