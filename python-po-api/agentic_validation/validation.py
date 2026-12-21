"""Pilot decision: deterministic comparison, no database writes."""
import re
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal
from .fields import amount_value


class Expected(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    invoice_number: str = Field(min_length=1, max_length=80)
    po_number: str = Field(min_length=1, max_length=80)
    lr_number: str = Field(min_length=1, max_length=80)
    freight_amount: str = Field(min_length=1, max_length=40)
    # Site/customer must configure permitted sender addresses independently.
    supporting_document_type: Literal["receiving", "confirmation_email"] = "confirmation_email"
    confirmation_sender: str | None = Field(default=None, min_length=3, max_length=200)
    receiving_reference: str | None = Field(default=None, min_length=1, max_length=80)

    @model_validator(mode="after")
    def check_supporting_policy(self):
        if self.supporting_document_type == "confirmation_email" and not self.confirmation_sender:
            raise ValueError("confirmation_sender is required for confirmation_email")
        return self


def validate(data, expected):
    errors = list(data["warnings"])
    invoice = data["invoice"]
    for name, label in (("invoice_number", "Invoice no."), ("po_number", "Freight PO"), ("lr_number", "Invoice LR")):
        actual = invoice.get(name)
        wanted = getattr(expected, name).strip()
        if not actual:
            errors.append(f"{label} missing, unreadable or ambiguous on invoice.")
        elif actual.strip() != wanted:
            errors.append(f"{label} mismatch: expected {wanted}, extracted {actual}.")
    actual = amount_value(invoice.get("amount"))
    wanted = amount_value(expected.freight_amount)
    if actual is None or wanted is None:
        errors.append("Freight/taxable amount missing or invalid; gross total is not substituted.")
    elif actual != wanted:
        errors.append(f"Freight amount mismatch: expected {wanted}, extracted {actual}.")
    if not invoice.get("gstins_found"):
        errors.append("No GSTIN with the expected format found on invoice.")
    if data["checks"]["invoice_signature"] != "present":
        errors.append("Invoice PDF signature presence could not be confirmed.")
    if data["lr"].get("lr_number") != expected.lr_number.strip():
        errors.append("Independent LR number missing or does not exactly match the database LR.")
    if not data["lr_number_match"]["exact_match"]:
        errors.append("Invoice and independent LR numbers do not exactly match.")
    # The vision result is a candidate; do not mark a stamp/signature as passed
    # without a locally benchmarked detector and a business-approved policy.
    for check, label in (("lr_stamp", "LR stamp"), ("lr_signature", "LR signature")):
        if data["checks"][check] != "present":
            errors.append(f"{label} not confirmed by local evidence; manual review required.")
    if expected.supporting_document_type == "receiving":
        receipt = data.get("receiving_document", {})
        if not receipt:
            errors.append("Receiving document missing or unreadable.")
        if data.get("supporting_document_type") != "receiving":
            errors.append("No unambiguous page independently classified as receiving.")
        # Link to a trusted database field, not the reference guessed from the upload.
        linked = receipt.get("lr_number") == expected.lr_number.strip()
        if expected.receiving_reference:
            reference = expected.receiving_reference.strip()
            linked = linked or reference in (
                receipt.get("inward_reference_candidate"), receipt.get("outward_reference_candidate"))
        if not linked:
            errors.append("Receiving document could not be linked to the exact LR or trusted receiving reference.")
        for key, label in (("stamp_visible", "Receiving stamp"), ("signature_visible", "Receiving signature")):
            if receipt.get(key) != "present":
                errors.append(f"{label} not confirmed as visible.")
    else:
        email = data["confirmation_email"]
        if email.get("email_purpose") == "rate_approval_candidate":
            errors.append("Email concerns freight rate approval; this is not shipment delivery confirmation.")
        sender_addresses = re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", email.get("sender") or "", re.I)
        if len(sender_addresses) != 1 or sender_addresses[0].lower() != expected.confirmation_sender.strip().lower():
            errors.append("Confirmation document sender missing or does not match the permitted sender.")
        ref = re.escape(expected.lr_number.strip())
        if not re.search(r"(?<![A-Za-z0-9])" + ref + r"(?![A-Za-z0-9])", email.get("reference_text", "")):
            errors.append("Confirmation document does not contain the exact LR reference.")
        if not email.get("approval_lines") or email.get("negative_or_conditional"):
            errors.append("Confirmation document does not contain an unambiguous affirmative confirmation.")
    # No production approvals: stamp/signature and screenshot authenticity remain unverified.
    return {
        "status": "invalid" if errors else "review_required",
        "candidate_status": "invalid" if errors else "valid",
        "approval_allowed": False,
        "reasons": list(dict.fromkeys(errors)) or [
            "Data checks passed; visual signature/stamp candidates and supporting document authenticity are not verified."
        ],
    }
