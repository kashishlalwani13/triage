"""Run the ERP integration worker inside the app, so the hosted demo sends requests without a separate server.

Started once per app process (st.cache_resource), as a background thread, the first time any page loads. It uses
exactly the same code as src/erp_worker.py. If SUPABASE_URL or SUPABASE_SECRET_KEY isn't set, it doesn't start, and
requests simply wait as "Queued".

Honest limit: the free host puts the app to sleep when nobody visits. While asleep, requests wait in the outbox;
the next visit wakes the app and the worker sends them. Production would run the worker as its own always-on
service. Running this and src/erp_worker.py at the same time is safe: each request is claimed by one worker, and
the idempotency key makes any resend harmless.
"""

import os
import sys
import threading
import time
from pathlib import Path

import psycopg
import streamlit as st

sys.path.append(str(Path(__file__).resolve().parents[1] / "src"))   # reuse the worker's code from src/

from check_connection import get_database_url  # noqa: E402
from erp_worker import (  # noqa: E402
    claim_next_request, erp_endpoint, load_rules, release_stuck_requests, send_with_retries)

POLL_SECONDS = 5
RESTART_AFTER_ERROR_SECONDS = 15


def _run_forever() -> None:
    url, headers = erp_endpoint()
    while True:   # outer loop: if the database connection drops, wait and reconnect instead of dying
        try:
            with psycopg.connect(get_database_url(), autocommit=True) as conn:
                timeout, waits = load_rules(conn)
                release_stuck_requests(conn)
                while True:
                    request = claim_next_request(conn)
                    if request:
                        send_with_retries(conn, url, headers, timeout, waits, request)
                    else:
                        time.sleep(POLL_SECONDS)
        except Exception as error:   # keep the worker alive; the error shows in the host's logs
            print(f"ERP worker error, restarting in {RESTART_AFTER_ERROR_SECONDS} s: {error}")
            time.sleep(RESTART_AFTER_ERROR_SECONDS)


@st.cache_resource   # once per app process, however many visitors or pages
def start_background_worker() -> bool:
    if not (os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SECRET_KEY")):
        from dotenv import load_dotenv
        load_dotenv()   # local runs keep the keys in .env
    if not (os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SECRET_KEY")):
        print("ERP worker not started: SUPABASE_URL or SUPABASE_SECRET_KEY is not set.")
        return False
    threading.Thread(target=_run_forever, name="erp-worker", daemon=True).start()
    print("ERP worker started in the background.")
    return True
