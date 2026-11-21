"""Create SYNTHETIC purchase orders, receipts and supplier invoices, to exercise the three-way match.

Run:  python src/simulate_procurement.py

Each purchase order has one line, ordered in a box or case of a real FDA GUDID device (so the unit conversions are
real). Its invoice is built to show one known situation from the rule book (procurement_sim.mix): a clean match,
billed in eaches instead of boxes, a price variance, billing more than was received, no receipt, a duplicate
invoice, or a unit we can't convert. The intended situation is NOT stored anywhere the matcher can see: the
matcher must work it out from the documents alone, and its counts can be compared with the plan printed here.

Safe to re-run: earlier simulated data (PO numbers starting 'SIM-PO-') is deleted first. A fixed seed means every
run produces the same documents.
"""

import random

import psycopg
import yaml

from check_connection import get_database_url

SETTINGS_PATH = "config/settings.yaml"
NO_CONVERSION_UOM = "DZ"   # a "dozen": no item in the catalog has a conversion for it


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
    conn.execute(f"delete from purchase_orders where po_number like 'SIM-PO-%'")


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


def insert_invoice(conn, supplier_id, invoice_number, po_id, po_line_id, item_id, quantity, uom, price) -> None:
    invoice_id = conn.execute(
        "insert into invoices (supplier_id, invoice_number, po_id) values (%s, %s, %s) returning invoice_id",
        (supplier_id, invoice_number, po_id)).fetchone()[0]
    conn.execute(
        """insert into invoice_lines (invoice_id, po_line_id, item_id, quantity, uom, unit_price)
           values (%s, %s, %s, %s, %s, %s)""",
        (invoice_id, po_line_id, item_id, quantity, uom, price))


def create_purchase_order(conn, number: int, situation: str, item: tuple, rng: random.Random) -> None:
    item_id, supplier_id, uom, base_units, price_each = item
    quantity = rng.randint(2, 6)                                # boxes or cases ordered
    po_price = round(float(price_each) * float(base_units), 4)  # price per box or case

    po_id = conn.execute(
        "insert into purchase_orders (po_number, supplier_id) values (%s, %s) returning po_id",
        (f"SIM-PO-{number:04d}", supplier_id)).fetchone()[0]
    po_line_id = conn.execute(
        """insert into po_lines (po_id, line_number, item_id, quantity, uom, unit_price)
           values (%s, 1, %s, %s, %s, %s) returning po_line_id""",
        (po_id, item_id, quantity, uom, po_price)).fetchone()[0]

    # The dock receives everything, except: nothing yet (no_receipt), or one box short (over_receipt).
    if situation != "no_receipt":
        received = quantity - 1 if situation == "over_receipt" else quantity
        receipt_id = conn.execute("insert into receipts (po_id) values (%s) returning receipt_id",
                                  (po_id,)).fetchone()[0]
        conn.execute("insert into receipt_lines (receipt_id, po_line_id, quantity, uom) values (%s, %s, %s, %s)",
                     (receipt_id, po_line_id, received, uom))

    # The invoice, as the supplier would send it in each situation.
    bill_qty, bill_uom, bill_price = quantity, uom, po_price
    if situation == "uom_billed":       # same goods and money, counted in eaches
        bill_qty, bill_uom, bill_price = int(quantity * base_units), "EA", float(price_each)
    elif situation == "price_var":      # 8% over the PO price: beyond the 2% tolerance
        bill_price = round(po_price * 1.08, 4)
    elif situation == "no_conversion":  # a unit the catalog can't convert
        bill_uom = NO_CONVERSION_UOM

    invoice_number = f"INV-{supplier_id}-{number:04d}"
    insert_invoice(conn, supplier_id, invoice_number, po_id, po_line_id, item_id, bill_qty, bill_uom, bill_price)
    if situation == "dup_invoice":      # the supplier sends the very same invoice again
        insert_invoice(conn, supplier_id, invoice_number, po_id, po_line_id, item_id, bill_qty, bill_uom, bill_price)


def main() -> None:
    settings = load_sim_settings()
    rng = random.Random(settings["seed"])
    with psycopg.connect(get_database_url()) as conn:   # one transaction: all documents are created, or none
        delete_previous_simulation(conn)
        items = orderable_items(conn)
        plan = plan_situations(settings, rng)
        for number, situation in enumerate(plan, start=1):
            create_purchase_order(conn, number, situation, rng.choice(items), rng)

    counts = {s: plan.count(s) for s in settings["mix"]}
    print("Created SYNTHETIC purchasing data:")
    for situation, count in counts.items():
        print(f"  {situation:<15} {count} purchase orders")
    print(f"  {'total':<15} {len(plan)} purchase orders, {len(plan) + counts['dup_invoice']} invoices")


if __name__ == "__main__":
    main()
