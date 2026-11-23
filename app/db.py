"""Shared helpers for every page: database access, the role switcher and the simulated-data note.

Business rules live in the database (sql/). Pages only collect input and show results.
"""

import os
from pathlib import Path

import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv

from background_worker import start_background_worker
from ui import apply_style, header

# Sidebar label -> the role code stored on every action (matches the checks in sql/schema.sql).
ROLES = {
    "Nurse": "NURSE",
    "Call-Center Agent": "CALL_CENTER_AGENT",
    "Dispatch": "DISPATCH",
    "Buyer": "BUYER",
    "On-Call Admin": "ON_CALL_ADMIN",
    "AP Clerk": "AP_CLERK",
}
SIMULATED_NOTE = "Simulated data: FDA device facts are real; units, people, prices and requests are synthetic. Mock ERP."


@st.cache_resource
def _open_connection():
    load_dotenv(override=True)   # .env wins over a stale DATABASE_URL in the terminal (see src/check_connection.py)
    url = os.getenv("DATABASE_URL")
    if not url:
        st.error("DATABASE_URL is missing. Copy .env.example to .env and fill it in.")
        st.stop()
    # autocommit: every action is saved immediately, so other pages see it on their next refresh.
    return psycopg.connect(url, autocommit=True)


def get_connection():
    """One shared connection, reopened if it dropped (e.g. after the laptop slept)."""
    conn = _open_connection()
    if conn.closed or conn.broken:
        _open_connection.clear()
        conn = _open_connection()
    return conn


def _run(sql: str, params=None):
    """Run one statement. If the connection was dropped (Supabase closes idle ones), reconnect and try once more.

    A retry is safe here: new requests carry an idempotency key, and act_on_request re-checks
    the status, so a repeated statement can't create a duplicate or apply an action twice.
    """
    try:
        return get_connection().execute(sql, params)
    except psycopg.OperationalError:
        _open_connection.clear()
        return get_connection().execute(sql, params)


def query(sql: str, params=None) -> pd.DataFrame:
    cursor = _run(sql, params)
    columns = [col.name for col in cursor.description]
    return pd.DataFrame(cursor.fetchall(), columns=columns)


def execute(sql: str, params=None) -> None:
    _run(sql, params)


CHECKS = Path(__file__).resolve().parents[1] / "sql" / "checks"


def check(name: str) -> pd.DataFrame:
    """Run a saved query from sql/checks/ by name. The dashboard uses only these, so every number on it can be
    reproduced by running the same file:  python src/run_sql.py sql/checks/<name>.sql"""
    return query((CHECKS / f"{name}.sql").read_text())


def setup_page(title: str) -> str:
    """Page title, role switcher and simulated-data note. Returns the current role code, e.g. 'NURSE'."""
    st.set_page_config(page_title=f"Triage · {title}", page_icon=":material/local_hospital:", layout="wide")
    start_background_worker()   # the ERP worker: starts once per app process, on the first page view

    # The role lives in role_label, which survives switching pages. The widget has its own key ("_role"), seeded from
    # role_label on every run and copied back when changed. (Passing index= without a key made Streamlit treat the box
    # as a new widget after each change, so every second change was ignored.)
    st.session_state.setdefault("role_label", "Nurse")
    st.session_state._role = st.session_state.role_label

    def keep_role():
        st.session_state.role_label = st.session_state._role

    st.sidebar.selectbox("Acting as", list(ROLES), key="_role", on_change=keep_role)
    st.sidebar.caption("No login in this demo: pick a role. It's recorded on every action.")

    apply_style()
    header(title, st.session_state.role_label, SIMULATED_NOTE)
    if title != "Triage":
        st.title(title)
    return ROLES[st.session_state.role_label]
