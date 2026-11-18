"""Integration worker: sends approved requests to the mock ERP over a real HTTP call, safely.

Run:  python src/erp_worker.py          keeps running, checks the outbox every 5 seconds
      python src/erp_worker.py --once   sends whatever is waiting, then stops

How it stays safe:
- Every request carries its own idempotency key (created with the request, never by this worker).
  Retries resend the SAME key, so the ERP returns the existing record instead of creating a second one.
- A call that gets no reply in time is treated as failed, even though the ERP may have saved it.
  That's fine: the retry with the same key finds it.
- Waits between retries grow (1 s, 2 s, 4 s from the rule book). After the last retry the request
  goes to integration_errors for a person to look at.
- Every attempt is logged in integration_log, and the result flows back to requests.erp_status.
"""

import os
import sys
import time

import psycopg
import requests
from dotenv import load_dotenv

from check_connection import get_database_url

READY_STATUSES = ["APPROVED", "ACKNOWLEDGED", "FULFILLED", "EXPEDITED"]   # approved, or acted on after approval
POLL_SECONDS = 5


def erp_endpoint() -> tuple[str, dict]:
    """The mock ERP's web address and the headers that carry the secret server key."""
    load_dotenv(override=True)
    base_url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    if not base_url or not key:
        sys.exit("SUPABASE_URL or SUPABASE_SECRET_KEY is missing in .env (see .env.example).")
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):   # a legacy service_role key is a JWT and also goes in the Authorization header
        headers["Authorization"] = f"Bearer {key}"
    return f"{base_url.rstrip('/')}/rest/v1/rpc/mock_erp_create_requisition", headers


def load_rules(conn) -> tuple[float, list[float]]:
    """Read the timeout and retry waits from the rule book copy in the database."""
    rules = dict(conn.execute("select key, value from settings where key like 'integration.%'").fetchall())
    timeout = float(rules["integration.timeout_sec"])
    waits = [float(w) for w in rules["integration.retry_waits_sec"].split(",")]
    return timeout, waits


def release_stuck_requests(conn) -> None:
    """If the worker stopped mid-send last time, put those requests back in the outbox.
    Safe because of the idempotency key: resending can't create a duplicate. Assumes one worker runs at a time."""
    conn.execute("update requests set erp_status = 'NOT_SENT' where erp_status = 'SENDING'")


def claim_next_request(conn):
    """Take the oldest waiting request and mark it SENDING, in one step, so it can't be picked twice."""
    return conn.execute(
        """
        update requests set erp_status = 'SENDING'
        where request_id = (
            select request_id from requests
            where erp_status = 'NOT_SENT' and status = any(%s)
            order by submitted_at
            limit 1
            for update skip locked)
        returning request_id, idempotency_key, item_id, quantity, uom
        """,
        (READY_STATUSES,),
    ).fetchone()


def call_erp(url: str, headers: dict, timeout: float, request) -> tuple[bool, int | None, dict | str]:
    """One attempt. Returns (succeeded, http_status, reply or error message)."""
    request_id, key, item_id, quantity, uom = request
    body = {"p_idempotency_key": str(key), "p_request_id": request_id,
            "p_item_id": item_id, "p_quantity": quantity, "p_uom": uom}
    try:
        response = requests.post(url, json=body, headers=headers, timeout=timeout)
    except requests.Timeout:
        return False, None, f"No reply within {timeout:g} s (the ERP may still have saved it)"
    except requests.RequestException as error:
        return False, None, f"Network error: {error}"
    if response.ok:
        return True, response.status_code, response.json()
    return False, response.status_code, response.text[:200]


def log_attempt(conn, request_id, attempt, succeeded, http_status, erp_number=None, already_had_it=None, error=None):
    conn.execute(
        """insert into integration_log
               (request_id, attempt_number, succeeded, http_status, erp_number, erp_already_had_it, error_message)
           values (%s, %s, %s, %s, %s, %s, %s)""",
        (request_id, attempt, succeeded, http_status, erp_number, already_had_it, error),
    )


def mark_sent(conn, request_id, erp_number, attempt, already_had_it) -> None:
    note = f"{erp_number}, attempt {attempt}" + (" (ERP already had it: no duplicate)" if already_had_it else "")
    with conn.transaction():   # status and history change together, or not at all
        conn.execute("update requests set erp_status = 'SENT' where request_id = %s", (request_id,))
        conn.execute("""insert into request_events (request_id, event_type, actor_role, note)
                        values (%s, 'SENT_TO_ERP', 'SYSTEM', %s)""", (request_id, note))


def mark_failed(conn, request_id, attempts, last_error) -> None:
    with conn.transaction():
        conn.execute("update requests set erp_status = 'FAILED' where request_id = %s", (request_id,))
        conn.execute("""insert into integration_errors (request_id, attempts, last_error)
                        values (%s, %s, %s)""", (request_id, attempts, last_error))
        conn.execute("""insert into request_events (request_id, event_type, actor_role, note)
                        values (%s, 'ERP_FAILED', 'SYSTEM', %s)""",
                     (request_id, f"Failed after {attempts} attempts; moved to the integration error queue"))


def send_with_retries(conn, url, headers, timeout, waits, request) -> str:
    """Try once, then retry after each wait. Always the same request, so always the same idempotency key."""
    request_id = request[0]
    total_attempts = len(waits) + 1
    for attempt in range(1, total_attempts + 1):
        succeeded, http_status, result = call_erp(url, headers, timeout, request)
        if succeeded:
            log_attempt(conn, request_id, attempt, True, http_status,
                        erp_number=result["erp_number"], already_had_it=result["already_existed"])
            mark_sent(conn, request_id, result["erp_number"], attempt, result["already_existed"])
            extra = "  (ERP already had it: no duplicate)" if result["already_existed"] else ""
            print(f"#{request_id:<5} SENT    {result['erp_number']}  attempt {attempt}{extra}")
            return "SENT"
        log_attempt(conn, request_id, attempt, False, http_status, error=result)
        print(f"#{request_id:<5} attempt {attempt} failed: {result}")
        if attempt < total_attempts:
            time.sleep(waits[attempt - 1])
    mark_failed(conn, request_id, total_attempts, result)
    print(f"#{request_id:<5} FAILED  after {total_attempts} attempts -> integration_errors")
    return "FAILED"


def main() -> None:
    run_once = "--once" in sys.argv
    url, headers = erp_endpoint()
    with psycopg.connect(get_database_url(), autocommit=True) as conn:
        timeout, waits = load_rules(conn)
        release_stuck_requests(conn)
        print(f"Worker started. Timeout {timeout:g} s, retry waits {waits}.")
        results = {"SENT": 0, "FAILED": 0}
        while True:
            request = claim_next_request(conn)
            if request:
                results[send_with_retries(conn, url, headers, timeout, waits, request)] += 1
            elif run_once:
                break
            else:
                time.sleep(POLL_SECONDS)
        print(f"Done. Sent {results['SENT']}, failed {results['FAILED']}.")


if __name__ == "__main__":
    main()
