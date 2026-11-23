"""Proof run for the mock ERP integration: send many synthetic requests through the real worker and count
what happened, so the results come from a real run, not from a claim.

Run:  python src/integration_proof.py          100 requests, removed afterwards (keeps the live board tidy)
      python src/integration_proof.py 50 --keep

Creates small Regular requests (under the approval limit, so they're approved at once) named 'ERP PROOF',
sends them with the same code the worker uses, prints the numbers, then deletes them unless --keep is given.
"""

import sys

import psycopg

from check_connection import get_database_url
from erp_worker import claim_next_request, erp_endpoint, load_rules, send_with_retries

PROOF_NAME = "ERP PROOF"


def create_requests(conn, how_many: int) -> None:
    """Insert synthetic requests: random unit, random stock item, 1 base unit (each, or a box for gloves)."""
    conn.execute(
        """
        insert into requests (unit_id, item_id, quantity, uom, request_type, path, requested_by, entered_by_role)
        select (select unit_id from units order by random() + g * 0 limit 1),
               c.item_id, 1, c.uom, 'REGULAR', 'DIRECT', %s, 'NURSE'
        from generate_series(1, %s) g
        cross join lateral (
            select item_id, uom from uom_conversions
            where source = 'BASE' and item_id in (select item_id from items where item_type = 'STOCK')
            order by random() + g * 0 limit 1) c
        """,
        (PROOF_NAME, how_many),
    )


def summarize(conn) -> list[tuple[str, int]]:
    """Count what happened, only for the proof requests."""
    row = conn.execute(
        """
        with proof as (select request_id, erp_status from requests where requested_by = %s),
        log as (select l.* from integration_log l join proof using (request_id))
        select
            (select count(*) from proof),
            (select count(*) from proof where erp_status = 'SENT'),
            (select count(*) from proof where erp_status = 'FAILED'),
            (select count(*) from log),
            (select count(*) from log where not succeeded and http_status = 503),
            (select count(*) from log where not succeeded and http_status is null),
            (select count(*) from log where erp_already_had_it),
            (select count(*) from (select request_id from erp_requisitions
                                   where request_id in (select request_id from proof)
                                   group by request_id having count(*) > 1) d)
        """,
        (PROOF_NAME,),
    ).fetchone()
    labels = [
        "Requests created",
        "Sent to the ERP",
        "Moved to the error queue (all retries failed)",
        "HTTP calls made (first tries + retries)",
        "Calls refused: ERP unavailable, nothing saved (HTTP 503)",
        "Calls with no reply in time (the ERP may have saved them)",
        "Retries where the ERP already had the record",
        "Requests with more than one ERP record (duplicates)",
    ]
    return list(zip(labels, row))


def remove_proof_data(conn) -> None:
    proof = "select request_id from requests where requested_by = %s"
    erp = f"select erp_req_id from erp_requisitions where request_id in ({proof})"
    conn.execute(f"delete from po_lines where po_id in (select po_id from purchase_orders where erp_req_id in ({erp}))",
                 (PROOF_NAME,))
    conn.execute(f"delete from purchase_orders where erp_req_id in ({erp})", (PROOF_NAME,))
    for table in ("integration_log", "integration_errors", "request_events", "pages", "erp_requisitions"):
        conn.execute(f"delete from {table} where request_id in ({proof})", (PROOF_NAME,))
    conn.execute("delete from requests where requested_by = %s", (PROOF_NAME,))


def main() -> None:
    numbers = [a for a in sys.argv[1:] if a.isdigit()]
    how_many = int(numbers[0]) if numbers else 100
    keep = "--keep" in sys.argv
    url, headers = erp_endpoint()

    with psycopg.connect(get_database_url(), autocommit=True) as conn:
        timeout, waits = load_rules(conn)
        create_requests(conn, how_many)
        print(f"Created {how_many} '{PROOF_NAME}' requests. Sending (this takes a minute or two)...")
        while (request := claim_next_request(conn)) is not None:
            send_with_retries(conn, url, headers, timeout, waits, request)

        print("\nResults")
        for label, value in summarize(conn):
            print(f"  {label:<58} {value}")

        if keep:
            print(f"\nKept the '{PROOF_NAME}' requests.")
        else:
            remove_proof_data(conn)
            print(f"\nRemoved the '{PROOF_NAME}' requests and their records (live board stays tidy).")


if __name__ == "__main__":
    main()
