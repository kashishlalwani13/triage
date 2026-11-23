"""Create SYNTHETIC purchase orders, receipts and supplier invoices, to exercise the three-way match.

Run:  python src/simulate_procurement.py              batch: 60 POs from a fixed seed (reproducible results)
      python src/simulate_procurement.py --stream 5   stream for 5 minutes: new documents every 10 seconds

Batch: each purchase order has one line, ordered in a box or case of a real FDA GUDID device (so the unit
conversions are real). Its invoice is built to show one known situation from the rule book (procurement_sim.mix):
a clean match, billed in eaches instead of boxes, a price variance, billing more than was received, no receipt, a
duplicate invoice, or a unit we can't convert. The intended situation is NOT stored anywhere the matcher can see:
the matcher (triggers in sql/three_way_match.sql) must work it out from the documents alone, and its counts can be
compared with the plan printed here. Earlier batch documents (PO numbers starting 'SIM-PO-') are replaced.

Stream: every 10 seconds it (1) delivers and invoices purchase orders the mock ERP created from nurses' non-stock
requests, so a request can be followed all the way to its invoice, (2) adds one standalone synthetic PO, and
(3) sometimes delivers goods that arrived late, which releases invoices held for "no receipt" automatically.
"""

import random
import sys
import time

import psycopg
import yaml

from check_connection import get_database_url

SETTINGS_PATH = "config/settings.yaml"
NO_CONVERSION_UOM = "DZ"   # a "dozen": no item in the catalog has a conversion for it
STREAM_TICK_SECONDS = 10


def load_sim_settings() -> dict:
    with open(SETTINGS_PATH) as f:
        return yaml.safe_load(f)["procurement_sim"]


def delete_previous_simulation(conn) -> None:
    """Remove earlier simulated documents, children first (foreign keys)."""
    sim_pos = "select po_id from purchase_orders where po_number like 'SIM-PO-%'"
    sim_lines = f"select invoice_line_id from invoice_lines where invoice_id in (select invoice_id from invoices where po_id in ({sim_pos}))"
    conn.execute(f"delete from exception_actions where exception_id in (select exception_id from exceptions where match_id in (select match_id from match_results where invoice_line_id in ({sim_lines})))")
    conn.execute(f"delete from exceptions where match_id in (select match_id from match_results where invoice_line_id in ({sim_lines}))")
    conn.execute(f"delete from match_results where invoice_line_id in ({sim_lines})")
    conn.execute(f"delete from invoice_lines where invoice_line_id in ({sim_lines})")
    conn.execute(f"delete from invoices where po_id in ({sim_pos})")
    conn.execute(f"delete from receipt_lines where receipt_id in (select receipt_id from receipts where po_id in ({sim_pos}))")
    conn.execute(f"delete from receipts where po_id in ({sim_pos})")
    conn.execute(f"delete from po_lines where po_id in ({sim_pos})")
    conn.execute("delete from purchase_orders where po_number like 'SIM-PO-%'")


def orderable_items(conn) -> list[tuple]:
    """Items with a sensible real box or case size and a price: (item_id, supplier_id, uom, base_units_per_uom, price_per_each)."""
    return conn.execute(
        """
        select i.item_id, coalesce(i.default_supplier_id, (select min(supplier_id) from suppliers)),
               c.uom, c.base_units_per_uom, i.unit_price
        from items i
        join uom_conversions c on c.item_id = i.item_id
        where c.uom in ('BX', 'CS') and i.unit_price > 0
          -- Order only sensible pack sizes. Some real GUDID records list unusual packaging (a "case" of 240,000
          -- syringes, or of 10 gloves): real manufacturer data, left untouched, but odd next to synthetic prices.
          and c.base_units_per_uom between 10 and 5000
          and i.unit_price * c.base_units_per_uom between 5 and 5000
        order by i.item_id, c.uom
        """
    ).fetchall()


def plan_situations(settings: dict, rng: random.Random) -> list[str]:
    """Turn the mix (shares) into an exact, shuffled list of situations, one per purchase order."""
    total = settings["purchase_orders"]
    plan = []
    for situation, share in settings["mix"].items():
        plan += [situation] * round(total * share)
    plan = (plan + ["clean"] * total)[:total]   # rounding may leave a gap or an extra; pad or trim with clean
    rng.shuffle(plan)
    return plan


def pick_situation(settings: dict, rng: random.Random) -> str:
    """One situation at random, weighted by the mix (stream mode)."""
    mix = settings["mix"]
    return rng.choices(list(mix), weights=list(mix.values()))[0]


def insert_invoice(conn, supplier_id, invoice_number, po_id, po_line_id, item_id, quantity, uom, price) -> None:
    invoice_id = conn.execute(
        "insert into invoices (supplier_id, invoice_number, po_id) values (%s, %s, %s) returning invoice_id",
        (supplier_id, invoice_number, po_id)).fetchone()[0]
    conn.execute(   # the trigger on invoice_lines matches this line the moment it's saved
        """insert into invoice_lines (invoice_id, po_line_id, item_id, quantity, uom, unit_price)
           values (%s, %s, %s, %s, %s, %s)""",
        (invoice_id, po_line_id, item_id, quantity, uom, price))


def receive(conn, po_id, po_line_id, quantity, uom) -> None:
    receipt_id = conn.execute("insert into receipts (po_id) values (%s) returning receipt_id", (po_id,)).fetchone()[0]
    conn.execute(   # the trigger on receipt_lines re-matches any invoice already waiting for these goods
        "insert into receipt_lines (receipt_id, po_line_id, quantity, uom) values (%s, %s, %s, %s)",
        (receipt_id, po_line_id, quantity, uom))


def deliver_and_bill(conn, po, situation: str, invoice_number: str) -> None:
    """The dock receives the goods and the supplier sends an invoice, as each situation would play out.
    po = (po_id, po_line_id, supplier_id, item_id, quantity, uom, po_price, base_units, price_each)."""
    po_id, po_line_id, supplier_id, item_id, quantity, uom, po_price, base_units, price_each = po

    # Everything arrives, except: nothing yet (no_receipt), or one unit short (over_receipt).
    if situation != "no_receipt":
        received = quantity - 1 if situation == "over_receipt" and quantity > 1 else quantity
        receive(conn, po_id, po_line_id, received, uom)

    bill_qty, bill_uom, bill_price = quantity, uom, po_price
    if situation == "uom_billed":       # same goods and money, counted in eaches
        bill_qty, bill_uom, bill_price = int(quantity * base_units), "EA", float(price_each)
    elif situation == "price_var":      # 8% over the PO price: beyond the 2% tolerance
        bill_price = round(float(po_price) * 1.08, 4)
    elif situation == "no_conversion":  # a unit the catalog can't convert
        bill_uom = NO_CONVERSION_UOM
    elif situation == "over_receipt" and quantity == 1:   # can't receive "one short" of 1, so bill one extra
        bill_qty = 2

    insert_invoice(conn, supplier_id, invoice_number, po_id, po_line_id, item_id, bill_qty, bill_uom, bill_price)
    if situation == "dup_invoice":      # the supplier sends the very same invoice again
        insert_invoice(conn, supplier_id, invoice_number, po_id, po_line_id, item_id, bill_qty, bill_uom, bill_price)


def create_synthetic_po(conn, po_number: str, situation: str, item: tuple, rng: random.Random) -> None:
    """One standalone synthetic PO for 2-6 boxes or cases, then its receipt and invoice."""
    item_id, supplier_id, uom, base_units, price_each = item
    quantity = rng.randint(2, 6)
    po_price = round(float(price_each) * float(base_units), 4)   # price per box or case
    po_id = conn.execute("insert into purchase_orders (po_number, supplier_id) values (%s, %s) returning po_id",
                         (po_number, supplier_id)).fetchone()[0]
    po_line_id = conn.execute(
        """insert into po_lines (po_id, line_number, item_id, quantity, uom, unit_price)
           values (%s, 1, %s, %s, %s, %s) returning po_line_id""",
        (po_id, item_id, quantity, uom, po_price)).fetchone()[0]
    deliver_and_bill(conn, (po_id, po_line_id, supplier_id, item_id, quantity, uom, po_price, base_units, price_each),
                     situation, f"INV-{supplier_id}-{po_number.removeprefix('SIM-PO-')}")


def erp_pos_waiting_for_goods(conn) -> list[tuple]:
    """POs the mock ERP created from real nurse requests (not test records) that have no invoice yet."""
    return conn.execute(
        """
        select po.po_id, pl.po_line_id, po.supplier_id, pl.item_id, pl.quantity, pl.uom, pl.unit_price,
               c.base_units_per_uom, i.unit_price, po.po_number
        from purchase_orders po
        join erp_requisitions e on e.erp_req_id = po.erp_req_id
        join po_lines pl        on pl.po_id = po.po_id
        join items i            on i.item_id = pl.item_id
        join uom_conversions c  on c.item_id = pl.item_id and c.uom = pl.uom
        where e.request_id > 0
          and not exists (select 1 from invoices inv where inv.po_id = po.po_id)
        order by po.po_id
        """
    ).fetchall()


def late_delivery(conn, rng: random.Random) -> str | None:
    """Half the time, goods arrive for one invoice that's waiting on them, which releases it automatically."""
    waiting = conn.execute(
        """
        select pl.po_id, pl.po_line_id, pl.quantity, pl.uom, po.po_number
        from po_lines pl join purchase_orders po on po.po_id = pl.po_id
        where exists (select 1 from invoice_lines il where il.po_line_id = pl.po_line_id)
          and not exists (select 1 from receipt_lines rl where rl.po_line_id = pl.po_line_id)
        order by random() limit 1
        """
    ).fetchone()
    if waiting and rng.random() < 0.5:
        po_id, po_line_id, quantity, uom, po_number = waiting
        receive(conn, po_id, po_line_id, quantity, uom)
        return po_number
    return None


def run_batch(settings: dict) -> None:
    rng = random.Random(settings["seed"])
    with psycopg.connect(get_database_url()) as conn:   # one transaction: all documents are created, or none
        delete_previous_simulation(conn)
        items = orderable_items(conn)
        plan = plan_situations(settings, rng)
        for number, situation in enumerate(plan, start=1):
            create_synthetic_po(conn, f"SIM-PO-{number:04d}", situation, rng.choice(items), rng)

    counts = {s: plan.count(s) for s in settings["mix"]}
    print("Created SYNTHETIC purchasing data:")
    for situation, count in counts.items():
        print(f"  {situation:<15} {count} purchase orders")
    print(f"  {'total':<15} {len(plan)} purchase orders, {len(plan) + counts['dup_invoice']} invoices")


def run_stream(settings: dict, minutes: float) -> None:
    rng = random.Random()   # no seed: a live stream is meant to vary
    stop_at = time.time() + minutes * 60
    print(f"Streaming SYNTHETIC purchasing documents for {minutes:g} min (Ctrl + C to stop early)...")
    with psycopg.connect(get_database_url(), autocommit=True) as conn:   # each document visible at once
        items = orderable_items(conn)
        while time.time() < stop_at:
            for po in erp_pos_waiting_for_goods(conn):   # the chain: nurse request -> ERP -> PO -> goods + invoice
                situation = pick_situation(settings, rng)
                deliver_and_bill(conn, po[:9], situation, f"INV-{po[2]}-{po[9]}")
                print(f"  {po[9]}: from a nurse's request, delivered and invoiced ({situation})")
            situation = pick_situation(settings, rng)
            po_number = f"SIM-PO-S{int(time.time())}"
            create_synthetic_po(conn, po_number, situation, rng.choice(items), rng)
            print(f"  {po_number}: new synthetic PO ({situation})")
            if (released := late_delivery(conn, rng)) is not None:
                print(f"  {released}: goods arrived late; any invoice waiting on them was re-matched")
            time.sleep(STREAM_TICK_SECONDS)
    print("Stream finished.")


def main() -> None:
    settings = load_sim_settings()
    if "--stream" in sys.argv:
        after = sys.argv[sys.argv.index("--stream") + 1:]
        run_stream(settings, float(after[0]) if after else 5)
    else:
        run_batch(settings)


if __name__ == "__main__":
    main()
