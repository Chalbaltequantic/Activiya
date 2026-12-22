"""Read native freight annexure tables independently of invoice and LR scans."""
from decimal import Decimal
import logging

from . import spatial_extractor as spatial

log = logging.getLogger("uvicorn.error")
REQUIRED = {"lr_number", "lr_date", "po_number", "customer_gstin",
            "customer_invoice_number", "amount"}
IDENTITY = ("lr_number", "lr_date", "po_number", "customer_gstin")
AMOUNT_BASES = {"taxable_value", "labelled_freight_or_taxable_value",
                "spatial_taxable_value", "freight_subtotal_tax_reconciliation",
                "rcm_freight_column_and_total", "rcm_native_charge_table_reconciliation", "rcm_native_single_freight_row_reconciliation", "rcm_scanned_ruled_row_reconciliation"}
TRANSPORT = {"vendor_name", "vendor_code", "origin", "destination",
             "vehicle_number", "shipment_number", "truck_type", "freight_type"}
# Extra labels are scoped to this document type; existing invoice rules stay unchanged.
ALIASES = {
    spatial.norm(alias): field
    for field, aliases in spatial.RULES["freight_detail_table_aliases"].items()
    for alias in aliases
}


def cell(value):
    return " ".join((value or "").split())


def header_name(value):
    label = spatial.norm(cell(value))
    if label in ALIASES:
        return ALIASES[label]
    key = spatial.INDEXES["invoice"].get(label)
    if key in REQUIRED | TRANSPORT:
        return key
    return None


def parse_table(rows):
    """Identify complete header sets, then read only cells in their columns."""
    for index, row in enumerate(rows[:5]):
        names = [header_name(value) for value in row]
        present = set(names) - {None}
        if not REQUIRED <= present or len(present & TRANSPORT) < 2:
            continue
        if any(names.count(key) != 1 for key in REQUIRED):
            return {"status": "ambiguous_headers", "rows": []}
        columns = {key: names.index(key) for key in REQUIRED}
        results = []
        for row_index, row in enumerate(rows[index+1:], index+2):
            raw = {key: cell(row[col]) if col < len(row) else ""
                   for key, col in columns.items()}
            if not any(raw[key] for key in IDENTITY):
                if raw["customer_invoice_number"]:
                    return {"status": "incomplete_row", "rows": results}
                # An amount without shipment identifiers is a footer, not a charge row.
                if raw["amount"] and not results:
                    return {"status": "incomplete_row", "rows": results}
                if raw["amount"]:
                    footer = spatial.typed(raw["amount"], "money")
                    amounts = [r["amount"] for r in results if r["amount"] is not None]
                    if not footer or Decimal(footer) != sum(map(Decimal, amounts), Decimal(0)):
                        return {"status": "inconsistent_footer", "rows": results}
                elif results and any(cell(v) for v in row):
                    # Do not silently ignore a later incomplete data row.
                    return {"status": "incomplete_row", "rows": results}
                continue
            typed = {key: spatial.typed(raw[key], spatial.FIELDS[key]["type"])
                     for key in (*IDENTITY, "amount")}
            if (not all(typed[k] for k in IDENTITY)
                    or raw["amount"] and typed["amount"] is None):
                return {"status": "incomplete_row", "rows": results}
            results.append({"table_row": row_index, **typed,
                            "customer_invoice_reference": raw["customer_invoice_number"] or None})
        return {"status": "read" if results else "no_data_rows", "rows": results}
    return None


def read_page(page, native):
    """Use native ruled tables only; no OCR or expected database values."""
    text = " " + spatial.norm(native) + " "
    for key in ("lr_number", "po_number", "customer_gstin"):
        labels = spatial.FIELDS[key]["aliases"] + [
            alias for alias, field in ALIASES.items() if field == key]
        if not any(" " + spatial.norm(alias) + " " in text for alias in labels):
            return None
    try:
        tables = page.find_tables().tables
        matches = []
        for index, table in enumerate(tables, 1):
            parsed = parse_table(table.extract())
            if parsed is not None:
                matches.append({"table": index, **parsed})
        if matches:
            return {"tables": matches, "method": "native_ruled_table"}
    except Exception as exc:
        log.warning("Freight detail table inspection unavailable: %s", type(exc).__name__)
    return None


def link_invoice(invoice, records, warnings):
    """Supplement missing invoice LR fields only after independent cross-linking."""
    if not records or not invoice:
        return invoice
    pages = sorted({r["page"] for r in records})
    evidence = {"status": "unlinked", "source_pages": pages, "method": "exact_po_gstin_freight_amount"}
    invoice["freight_detail_evidence"] = evidence

    def reject(status, message):
        evidence["status"] = status
        warnings.append("Freight detail: " + message)
        return invoice

    conflicts = set(invoice.get("conflicting_fields") or [])
    needed = {"invoice_number", "po_number", "amount", "customer_gstin", "lr_number", "lr_date"}
    if conflicts & needed:
        return reject("conflict", "invoice fields ambiguous; annexure cannot resolve a conflicting value")
    po = invoice.get("po_number")
    amount = spatial.typed(str(invoice.get("amount") or ""), "money")
    if not invoice.get("invoice_number") or not po or not amount or not invoice.get("gstins_found"):
        return reject("unlinked", "invoice number, PO, taxable amount or GSTIN unavailable")
    if invoice.get("amount_basis") not in AMOUNT_BASES:
        return reject("unlinked", "invoice freight amount basis not confirmed")
    if Decimal(amount) <= 0:
        return reject("unlinked", "invoice freight amount is not positive")
    tables = [(r["page"], table) for r in records for table in r["data"]["tables"]]
    if len(tables) != 1:
        return reject("ambiguous", "multiple matching tables; cannot establish a unique annexure")
    page, table = tables[0]
    if table["status"] != "read":
        return reject("unlinked", "table header, values or total could not be read consistently")
    rows = table["rows"]
    keys = {(r["po_number"], r["customer_gstin"], r["lr_number"], r["lr_date"]) for r in rows}
    if len(keys) != 1:
        return reject("ambiguous", "multiple PO, GSTIN, LR or LR date values in table")
    row_po, gstin, lr, lr_date = next(iter(keys))
    # Do not copy the annexure GSTIN to invoice or confuse material invoice references with the freight invoice.
    if row_po != po or gstin not in invoice["gstins_found"]:
        return reject("unlinked", "PO or Bill-To GSTIN does not exactly match the invoice")
    if invoice.get("customer_gstin") and invoice["customer_gstin"] != gstin:
        return reject("conflict", "Bill-To GSTIN disagrees with the invoice customer GSTIN")
    if invoice.get("vendor_gstin") and invoice["vendor_gstin"] == gstin and not invoice.get("customer_gstin"):
        return reject("conflict", "Bill-To GSTIN corresponds to the invoice vendor GSTIN")
    priced = [r for r in rows if r["amount"] is not None]
    # A single priced row and additional rows for goods invoice references are safe.
    # Multiple priced rows may be allocations, duplicates or multiple freight charges.
    if len(priced) != 1 or Decimal(priced[0]["amount"]) != Decimal(amount):
        return reject("unlinked", "one unambiguous priced freight row does not match the invoice taxable amount")
    if ((invoice.get("lr_number") and invoice["lr_number"] != lr)
            or (invoice.get("lr_date") and invoice["lr_date"] != lr_date)):
        return reject("conflict", "LR number or LR date disagrees with the main invoice")
    filled = []
    for field, value in (("lr_number", lr), ("lr_date", lr_date)):
        if not invoice.get(field):
            invoice[field] = value
            filled.append(field)
    evidence.update({"status": "linked", "source_pages": [page], "table": table["table"],
                     "table_rows": [r["table_row"] for r in rows], "fields_filled": filled,
                     "bill_to_gstin": gstin, "match_checks": {"po": True, "invoice_gstin": True, "freight_amount": True}})
    return invoice
