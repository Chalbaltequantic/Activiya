"""Resolve invoice GSTIN roles from independently linked document evidence."""
import re

GSTIN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def resolve_linked_roles(invoice):
    if not invoice:
        return invoice
    evidence = invoice.get("freight_detail_evidence") or {}
    if evidence.get("status") != "linked":
        return invoice
    checks = evidence.get("match_checks") or {}
    if not all(checks.get(key) is True for key in ("po", "invoice_gstin", "freight_amount")):
        return invoice
    if invoice.get("gstin_role_conflicts") or invoice.get("gstin_role_status") == "ambiguous":
        return invoice
    if any("gstin" in str(field) for field in invoice.get("conflicting_fields") or []):
        return invoice
    found = {g for g in invoice.get("gstins_found") or []
             if isinstance(g, str) and GSTIN.fullmatch(g)}
    customer = evidence.get("bill_to_gstin")
    if customer not in found:
        return invoice
    if any(invoice.get(key) not in (None, "", customer) for key in ("customer_gstin", "customer_gstin_candidate")):
        return invoice
    if customer in (invoice.get("vendor_gstin"), invoice.get("vendor_gstin_candidate")):
        return invoice
    invoice["customer_gstin"] = customer
    roles = {"customer_gstin": "linked_bill_to_gstin"}
    # Do not guess the supplier from arbitrary GSTIN ordering. Require a
    # unique remaining GSTIN whose PAN matches the independently read PAN.
    others = found - {customer}
    pan = str((invoice.get("additional_fields") or {}).get("pan_number") or "").strip().upper()
    if len(others) == 1:
        vendor = next(iter(others))
        if (re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan) and vendor[2:12] == pan
                and all(invoice.get(key) in (None, "", vendor) for key in ("vendor_gstin", "vendor_gstin_candidate"))):
            invoice["vendor_gstin"] = vendor
            roles["vendor_gstin"] = "unique_other_gstin_with_pan"
    invoice["gstin_role_evidence"] = roles
    invoice["gstin_role_status"] = "linked_document_evidence" if invoice.get("vendor_gstin") else "partial_or_candidates"
    return invoice
