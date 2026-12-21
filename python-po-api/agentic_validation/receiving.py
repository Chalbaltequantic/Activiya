"""Extract receiving-document evidence without inferring a delivery or identity."""
import re
from datetime import datetime

from .fields import unique, lr_fields


def read_receiving(text, visual):
    # Inward/outward registers are not automatically linked to an LR.
    outward = unique(re.findall(
        r"\b(?:OUT(?:WARD)?)\s*(?:NO\.?\s*)?[:#-]\s*([A-Z0-9][A-Z0-9/._-]{1,39})\b", text, re.I))
    inward = unique(re.findall(
        r"\b(?:INWARD|RECEIVING|RECEIPT|POD)\s*(?:NO\.?|NUMBER|#)\s*[:#-]?\s*([A-Z0-9][A-Z0-9/._-]{1,39})\b", text, re.I))
    outward = outward if outward and any(c.isdigit() for c in outward) else None
    inward = inward if inward and any(c.isdigit() for c in inward) else None
    name = unique(re.findall(r"(?im)^\s*(?:received\s+by|receiver\s+name)\s*:\s*([^\r\n]+)", text))
    date = unique(re.findall(
        r"\b(?:receiving\s+date|received\s+on|delivery\s+date)\s*[:#-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b", text, re.I))
    normalized_date = None
    if date:
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y"):
            try:
                normalized_date = datetime.strptime(date, fmt).date().isoformat()
                break
            except ValueError:
                continue
    # A register reference by itself is NOT confirmed receiving or a delivery date.
    return {
        "outward_reference_candidate": outward,
        "inward_reference_candidate": inward,
        "receiving_date": normalized_date,
        "receiving_date_raw": date,
        "receiver_name_candidate": name,
        "lr_number": lr_fields(text)["lr_number"],
        "handwritten_text_candidate": visual.get("handwriting_text"),
        "stamp_text_candidate": visual.get("stamp_text"),
        "stamp_visible": visual.get("stamp_visible", "not_confirmed"),
        "signature_visible": visual.get("signature_visible", "not_confirmed"),
        "visual_evidence_status": visual.get("status", "disabled"),
        "authenticity": "not_verified",
        "text": text,
    }
