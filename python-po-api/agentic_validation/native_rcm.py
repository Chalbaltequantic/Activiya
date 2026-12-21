"""Conservative native freight-charge reconciliation for explicit RCM invoices."""
from decimal import Decimal
import re

from . import spatial_extractor as spatial

RULES = spatial.RULES["rcm_charge_table_aliases"]
CHARGES = {spatial.norm(label) for label in RULES["charges"]}
BASE = {spatial.norm(label) for label in RULES["base_freight"]}
TOTAL = {spatial.norm(label) for label in RULES["row_total"]}
DATES = {spatial.norm(label) for label in RULES["lr_date"]}
LR = {spatial.norm(label) for label in spatial.FIELDS["lr_number"]["aliases"]
      if label not in spatial.FIELDS["lr_number"].get("mode_sensitive", [])}
SUMMARY = {spatial.norm(label) for label in RULES["summary_total"]}
PLACEHOLDERS = {"", "-", "--", "–", "—"}


def text(value):
    return " ".join((value or "").split())


def money_cell(value):
    # Merged cells can include unused rows represented by dashes.
    lines = [x.strip() for x in (value or "").splitlines()
             if x.strip() not in PLACEHOLDERS]
    return spatial.typed(lines[0], "money") if len(lines) == 1 else None


def is_rcm(native):
    normalized = " " + spatial.norm(native) + " "
    if any(" " + spatial.norm(label) + " " in normalized
           for label in RULES["negative_rcm"]):
        return False
    lines = {spatial.norm(line) for line in native.splitlines()}
    return any(spatial.norm(label) in lines for label in RULES["positive_rcm"])


def read_summary(rows, total_column):
    totals = []
    for row in rows:
        if not any(text(v) for v in row):
            continue
        if text(row[0]) and spatial.norm(text(row[0])) in SUMMARY:
            value = money_cell(row[total_column]) if total_column < len(row) else None
            if not value:
                return None
            totals.append(value)
        for value in row:
            for line in (value or "").splitlines():
                label, sep, number = line.partition(":")
                if not sep:
                    continue
                name = spatial.norm(label)
                number = re.sub(r"\s+(?=\.\d+$)", "", number.strip())
                if name in SUMMARY:
                    parsed = spatial.typed(number, "money")
                    if not parsed:
                        return None
                    totals.append(parsed)
                elif re.match(r"^(?:cgst|sgst|igst|utgst|cess|total gst|gst amount)\b", name):
                    # Do not treat a tax-inclusive total as freight.
                    parsed = spatial.typed(number, "money")
                    if parsed is None or Decimal(parsed) != 0:
                        return None
    return next(iter(set(totals))) if len(set(totals)) == 1 else None


def reconcile_table(rows, invoice_lr):
    for index, row in enumerate(rows):
        labels = [spatial.norm(text(v)) for v in row]
        lr_cols = [i for i, label in enumerate(labels) if label in LR]
        totals = [i for i, label in enumerate(labels) if label in TOTAL]
        base = [i for i, label in enumerate(labels) if label in BASE]
        charges = [i for i, label in enumerate(labels) if label in CHARGES | BASE]
        dates = [i for i, label in enumerate(labels) if label in DATES]
        if len(lr_cols) != 1 or len(totals) != 1 or len(base) != 1 or len(charges) < 2:
            continue
        lr_col, total_col = lr_cols[0], totals[0]
        if index+1 >= len(rows):
            return None
        data = rows[index+1]
        if len(data) != len(row):
            return None
        lr = spatial.typed(text(data[lr_col]), "identifier")
        if not lr or lr != invoice_lr:
            return None
        values = [money_cell(data[i]) for i in charges]
        amount = money_cell(data[total_col])
        if not amount or any(v is None for v in values) or not money_cell(data[base[0]]):
            return None
        if Decimal(money_cell(data[base[0]])) <= 0 or Decimal(amount) <= 0:
            return None
        if sum(map(Decimal, values), Decimal(0)) != Decimal(amount):
            return None
        remaining = rows[index+2:]
        # A second LR data row is not handled by this single-LR rule.
        if any(lr_col < len(r) and spatial.typed(text(r[lr_col]), "identifier") for r in remaining):
            return None
        if read_summary(remaining, total_col) != amount:
            return None
        date = spatial.typed(text(data[dates[0]]), "date") if len(dates) == 1 else None
        return {"amount": amount, "lr_date": date, "header_row": index+1,
                "data_row": index+2, "charge_column_count": len(charges)}
    return None


def reconcile_single_amount(tables, invoice_lr):
    """Single shipment and explicit printed total, with no tax charged by carrier."""
    rules = spatial.RULES["rcm_single_row_aliases"]
    labels = {key: {spatial.norm(x) for x in values} for key, values in rules.items()}
    po_aliases = {spatial.norm(x) for x in spatial.FIELDS["po_number"]["aliases"]}
    possible = []
    for ti, rows in enumerate(tables):
        for ri, row in enumerate(rows):
            names = [spatial.norm(text(v)) for v in row]
            positions = [[i for i, name in enumerate(names) if name in group] for group in
                         (LR, DATES, TOTAL, labels["freight_type"], labels["origin"], labels["destination"])]
            if any(len(x) != 1 for x in positions):
                continue
            lr, date, total, kind, origin, dest = (x[0] for x in positions)
            if ri + 1 >= len(rows) or len(rows[ri+1]) != len(row):
                return None
            data = rows[ri+1]
            if spatial.typed(text(data[lr]), "identifier") != invoice_lr:
                return None
            if not text(data[origin]) or not text(data[dest]):
                return None
            day = spatial.typed(text(data[date]), "date")
            amount = money_cell(data[total])
            freight_type = spatial.norm(text(data[kind]))
            if not day or not amount or Decimal(amount) <= 0:
                return None
            if freight_type not in labels["rate_contract"] | labels["adhoc"]:
                return None
            if any(lr < len(r) and spatial.typed(text(r[lr]), "identifier") for r in rows[ri+2:]):
                return None
            po = [i for i, name in enumerate(names) if name in po_aliases]
            po_missing = len(po) == 1 and text(data[po[0]]) in PLACEHOLDERS
            possible.append({"table": ti+1, "amount": amount, "lr_date": day,
                "header_row": ri+1, "data_row": ri+2,
                "freight_type": "ADHOC" if freight_type in labels["adhoc"] else "RC",
                "po_status": "not_printed" if po_missing else None})
    if len(possible) != 1:
        return None
    # Collect only labelled totals, including a separate two/three-cell summary.
    # All tax amounts encountered must be zero; reject disagreement.
    totals = []
    for rows in tables:
        for row in rows:
            for cell in row:
                for line in (cell or "").splitlines():
                    label, sep, number = line.partition(":")
                    if not sep:
                        continue
                    name = spatial.norm(label)
                    if name in SUMMARY:
                        parsed = spatial.typed(number.strip(), "money")
                        if not parsed:
                            return None
                        totals.append(parsed)
                    elif re.match(r"^(?:cgst|sgst|igst|utgst|cess|total gst|gst amount)\b", name):
                        parsed = spatial.typed(number.strip(), "money")
                        if parsed is None or Decimal(parsed) != 0:
                            return None
    if set(totals) != {possible[0]["amount"]}:
        return None
    return possible[0]


def enrich(page, native, invoice, detail, warnings):
    # Only supplement unresolved values; never replace a core amount.
    if invoice.get("amount") or not invoice.get("lr_number") or not invoice.get("invoice_number"):
        return invoice
    if not is_rcm(native) or set(invoice.get("conflicting_fields") or []) & {
        "amount", "lr_number", "rcm", "gross_amount", "invoice_number"
    }:
        return invoice
    additional = invoice.get("additional_fields", {})
    if additional.get("rcm") is False:
        return invoice
    for key in ("gst_total", "cgst_amount", "sgst_amount", "igst_amount", "utgst_amount", "cess_amount"):
        value = additional.get(key)
        if value is not None and spatial.typed(str(value), "money") != "0.00":
            return invoice
    try:
        candidates = []
        tables = [table.extract() for table in page.find_tables().tables]
        for index, rows in enumerate(tables, 1):
            result = reconcile_table(rows, invoice["lr_number"])
            if result:
                candidates.append({"table": index, **result})
    except Exception:
        return invoice
    basis = "rcm_native_charge_table_reconciliation"
    if not candidates:
        single = reconcile_single_amount(tables, invoice["lr_number"])
        if single:
            candidates.append(single)
            basis = "rcm_native_single_freight_row_reconciliation"
    if len(candidates) != 1:
        return invoice
    result = candidates[0]
    existing_gross = invoice.get("gross_amount")
    if existing_gross and spatial.typed(str(existing_gross), "money") != result["amount"]:
        return invoice
    invoice["amount"] = result["amount"]
    invoice["amount_basis"] = basis
    if result.get("freight_type"):
        invoice["freight_type"] = result["freight_type"]
    if result.get("po_status") and not invoice.get("po_number"):
        invoice["po_status"] = result["po_status"]
    if result["lr_date"] and not invoice.get("lr_date") and "lr_date" not in invoice.get("conflicting_fields", []):
        invoice["lr_date"] = result["lr_date"]
    elif result["lr_date"] and invoice.get("lr_date") and result["lr_date"] != invoice["lr_date"]:
        invoice["lr_date"] = None
        invoice["conflicting_fields"] = sorted(set(invoice.get("conflicting_fields", [])) | {"lr_date"})
        detail["conflicting_fields"] = invoice["conflicting_fields"]
        warnings.append(f"Page {detail['page']}: conflicting LR date in RCM freight table")
    detail["native_rcm_reconciliation"] = {"method": invoice["amount_basis"], **result}
    return invoice
