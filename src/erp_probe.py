"""Diagnostic: force each mock ERP outcome over the real HTTP path and show what the worker actually sees.

Run:  python src/erp_probe.py

Answers two questions about the proof run:
1. Does a forced "ERP unavailable" reach us as HTTP 503, or does something in between retry it first?
   (If it's retried in between, the call takes longer and may still end in 503 after several tries.)
2. When we stop waiting for a slow reply, does the ERP still save the record, or is the save cancelled?
Uses negative request ids (-901, -902, -903), deleted at the end.
"""

import time
import uuid

import psycopg
import requests

from check_connection import get_database_url
from erp_worker import erp_endpoint

TIMEOUT = 2


def call(url, headers, request_id, key, simulate):
    body = {"p_idempotency_key": key, "p_request_id": request_id, "p_item_id": 1,
            "p_quantity": 1, "p_uom": "EA", "p_simulate": simulate}
    started = time.time()
    try:
        response = requests.post(url, json=body, headers=headers, timeout=TIMEOUT)
        outcome = f"HTTP {response.status_code}  {response.text[:90]}"
    except requests.Timeout:
        outcome = f"no reply within {TIMEOUT} s"
    return f"{outcome}  ({time.time() - started:.1f} s)"


def main() -> None:
    url, headers = erp_endpoint()
    print("OK   :", call(url, headers, -901, str(uuid.uuid4()), "OK"))
    print("FAIL :", call(url, headers, -902, str(uuid.uuid4()), "FAIL"))

    lost_key = str(uuid.uuid4())
    print("LOST :", call(url, headers, -903, lost_key, "LOST"))
    print("Waiting 5 s for the slow save to finish (or be cancelled)...")
    time.sleep(5)

    with psycopg.connect(get_database_url(), autocommit=True) as conn:
        saved = conn.execute("select erp_number from erp_requisitions where idempotency_key = %s",
                             (lost_key,)).fetchone()
        print("LOST record saved after we hung up:", saved[0] if saved else "NO (the save was cancelled)")
        probe = "select erp_req_id from erp_requisitions where request_id in (-901, -902, -903)"
        conn.execute(f"delete from po_lines where po_id in (select po_id from purchase_orders where erp_req_id in ({probe}))")
        conn.execute(f"delete from purchase_orders where erp_req_id in ({probe})")
        conn.execute("delete from erp_requisitions where request_id in (-901, -902, -903)")
    print("Probe records removed.")


if __name__ == "__main__":
    main()
