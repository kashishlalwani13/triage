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

st.info(
    "This is an open-source simulation. Device data comes from the FDA's public GUDID database; "
    "everything else is synthetic. The ERP is a mock, not a real system. "
    "Targets and limits are design choices, not hospital standards."
)
