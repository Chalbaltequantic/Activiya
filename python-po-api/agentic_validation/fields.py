"""Conservative, page-specific extraction. Expected database values never enter here."""
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime

from .parsers import invoice as original_invoice
from .parsers.common import extract_gstins, normalize_date
from .document_layout import invoice_continuation, continuation_cn_values, continuation_lr_dates, is_email_footer

# Common field vocabulary, shared by all vendor documents.
NUMBER_LABEL = r"(?:NO\.?|NUMBER|#)"
INVOICE_LABEL = r"(?:INVOICE|BILL)\s*" + NUMBER_LABEL
PO_LABEL = r"(?:FREIGHT\s+|CUSTOMER\s+)?(?:P\.?O\.?|PURCHASE\s+ORDER)\s*" + NUMBER_LABEL
LR_LABEL = r"(?:L\.?R\.?|G\.?R\.?|C\.?N\.?|LORRY\s+RECEIPT|CONSIGNMENT\s+NOTE|GOODS\s+RECEIPT)\s*" + NUMBER_LABEL
SERIAL_LABEL = r"(?:SERIAL\s*" + NUMBER_LABEL + r"|" + LR_LABEL + r")"
IDENTIFIER = r"([A-Z0-9][A-Z0-9/._-]{2,44})(?![A-Z0-9/._-])"
FREIGHT_LABEL = r"(?:TAXABLE\s+(?:VALUE|AMOUNT)|FREIGHT\s+(?:AMOUNT|CHARGES)|BASIC\s+FREIGHT)"
CURRENCY_LABEL = r"(?:[ \t]*\((?:₹|INR|RS\.?)\))?"
CURRENCY_VALUE = r"(?:(?:₹|INR|RS\.?)\s*)?"
MONEY = r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?![0-9.,])"


def unique(values):
    values = set(value.strip() for value in values if value and value.strip())
    return next(iter(values)) if len(values) == 1 else None


def labelled(text, label, pattern):
    return unique(re.findall(label + r"\s*[:#-]?\s*" + pattern, text, re.I))


def identifier_values(text, label, separator=r"[:#-]", require_digit=True):
    """Find distinct identifiers attached to a recognized field label."""
    values = re.findall(r"\b" + label + r"[ \t]*(?:\r?\n[ \t]*)?" + separator + r"\s*" + IDENTIFIER, text, re.I)
    # A hash is itself an explicit field separator.
    values += re.findall(r"\b" + label.replace(NUMBER_LABEL, r"#") + r"[ \t]*" + IDENTIFIER, text, re.I)
    return sorted({v for v in values if not require_digit or any(c.isdigit() for c in v)})


def amount_value(value):
    try:
        number = Decimal(str(value).replace(",", "").strip())
        if not number.is_finite() or number < 0 or number != number.quantize(Decimal("0.01")):
            return None
        return format(number.quantize(Decimal("0.01")), "f")
    except (InvalidOperation, ValueError):
        return None


def gstin_roles(text):
    """Use explicit role labels; header/party sections only yield candidates."""
    gstins = extract_gstins(text)
    gst_label = r"GST(?:IN|N|[ \t]+(?:N[O0]\.?|NUMBER))"
    code = r"(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])"
    roles = {
        "vendor": r"(?:SUPPLIER|VENDOR|TRANSPORTER|SELLER|SERVICE PROVIDER)",
        "customer": r"(?:CUSTOMER|BUYER|RECIPIENT|BILL(?:ED)? TO|SERVICE RECIPIENT)",
    }
    result = {"gstins_found": gstins}
    conflicts = []
    for key, label in roles.items():
        pattern = r"\b(?:" + label + r"(?:[’']S)?[ \t]*[:/-]?[ \t]*" + gst_label + r"|" + gst_label + r"[ \t]+OF[ \t]+" + label + r")"
        values = {v.upper() for v in re.findall(pattern + r"[ \t]*[:#-]?[ \t]*(?:\r?\n[ \t]*)?" + code + r"\b", text, re.I)}
        field = key + "_gstin"
        result[field] = unique(values)
        if len(values) > 1:
            conflicts.append(field)

    # The two sections are supported by the invoice's own headings, not
    # inferred simply from the order of two numbers in an arbitrary PDF.
    party = re.search(r"(?im)^[ \t]*(?:PARTY NAME|BILL(?:ED)? TO|CUSTOMER DETAILS|BUYER DETAILS)[ \t]*:", text)
    header_candidate = party_candidate = None
    if party and len(gstins) == 2:
        before, after = text[:party.start()], text[party.end():]
        first, second = extract_gstins(before), extract_gstins(after)
        if len(first) == len(second) == 1 and first[0] != second[0]:
            if re.search(gst_label, before, re.I) and re.search(gst_label, after, re.I):
                header_candidate, party_candidate = first[0], second[0]

    # Explicit company PAN/GST line is a strong supplier-role candidate,
    # and customer GST may occur after TO rather than a full BILL TO label.
    company = re.findall(r"(?im)^.*\bCOMPANY\s+PAN\b[^\n]*?"+gst_label+r"\s*[:#]?\s*"+code+r"\b", text)
    if len(set(company)) == 1:
        header_candidate = company[0].upper()
    if len(gstins) == 2:
        if result["customer_gstin"] and not header_candidate:
            other = [g for g in gstins if g != result["customer_gstin"]]
            if len(other)==1 and re.search(r"\bPAN\b[^\n]*"+gst_label+r"\s*[:#]?\s*"+re.escape(other[0]),text,re.I):
                header_candidate=other[0]
        if header_candidate and re.search(r"(?im)^\s*TO\s*:",text):
            other=[g for g in gstins if g!=header_candidate]
            if len(other)==1:
                party_candidate=other[0]
    result["vendor_gstin_candidate"] = result["vendor_gstin"] or header_candidate
    result["customer_gstin_candidate"] = result["customer_gstin"] or party_candidate
    # Conflicting explicit labels cannot be reinstated by location heuristics.
    for field in conflicts:
        result[field + "_candidate"] = None
    if result["vendor_gstin"] and result["vendor_gstin"] == result["customer_gstin"]:
        # Same GSTIN in two labelled roles is unusual; report for review.
        conflicts.extend(["vendor_gstin", "customer_gstin"])
        for field in ("vendor_gstin", "customer_gstin"):
            result[field] = result[field + "_candidate"] = None
    result["gstin_role_status"] = ("explicit_labels" if result["vendor_gstin"] and result["customer_gstin"]
        else "partial_or_candidates" if result["vendor_gstin_candidate"] or result["customer_gstin_candidate"]
        else "unassigned")
    if conflicts:
        result["gstin_role_status"] = "ambiguous"
    result["gstin_role_conflicts"] = sorted(set(conflicts))
    return result


def lr_date_values(text):
    label = r"(?:L\.?R\.?|C\.?N\.?|G\.?R\.?|CONSIGNMENT NOTE|LORRY RECEIPT)\s+DATE"
    raw = re.findall(r"\b" + label + r"[ \t]*[:#-][ \t]*(?:\r?\n[ \t]*)?(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}-\d{2}-\d{2})\b", text, re.I)
    return sorted({date for value in raw if (date := normalize_date(value))})


def invoice_identity_text(text):
    # Way Bill / E-Way Bill are transport document IDs, not freight Bill No.
    return re.sub(r"\b(?:E[\s-]*)?WAY[\s-]*BILL\b", "WAYBILL", text, flags=re.I)


def invoice_fields(text):
    try:
        result = original_invoice.parse(text)
    except InvalidOperation:
        result = {}
    # Keep legacy candidates separately; don't pass invoice table guesses as exact.
    result["legacy_candidates"] = dict(result)
    date = unique(re.findall(
        r"(?im)^\s*(?:INVOICE\s+|BILL\s+)?DATE[ 	]*:[ 	]*(?:\r?\n[ 	]*)?(\d{1,2}-[A-Za-z]{3}-\d{2,4})\b", text))
    if date and not result.get("invoice_date"):
        for fmt in ("%d-%b-%y", "%d-%b-%Y"):
            try:
                result["invoice_date"] = datetime.strptime(date, fmt).date().isoformat()
                break
            except ValueError:
                continue
    invoice_ids = identifier_values(invoice_identity_text(text), INVOICE_LABEL, require_digit=False)
    invoice_ids += re.findall(r"(?im)^[ \t]*INVOICE[ \t]*:[ \t]*" + IDENTIFIER, text)
    po_ids = identifier_values(text, PO_LABEL, require_digit=False)
    po_ids += identifier_values(text, r"(?:CUSTOMER\s+|FREIGHT\s+)P\.?O\.?", r":")
    lr_ids = identifier_values(text, LR_LABEL, require_digit=False)
    result["invoice_number"] = unique(invoice_ids)
    result["po_number"] = unique(po_ids)
    result["lr_number"] = unique(lr_ids)

    # Never substitute tax-inclusive totals for taxable freight.
    def money_values(label):
        values = re.findall(r"\b" + label + r"\b" + CURRENCY_LABEL
                            + r"\s*[:#-]?\s*" + CURRENCY_VALUE + MONEY, text, re.I)
        return sorted({value for raw in values if (value := amount_value(raw)) is not None})

    amounts = money_values(FREIGHT_LABEL)
    gross_amounts = money_values(r"GRAND\s+TOTAL")
    if not re.search(r"\bGRAND\s+TOTAL\b", text, re.I):
        gross_amounts = money_values(r"(?:TOTAL\s+AMOUNT|AMOUNT\s+PAYABLE)")
    result["amount"] = unique(amounts)
    result["gross_amount"] = unique(gross_amounts)
    result["conflicting_fields"] = [
        key for key, values in (
            ("invoice_number", invoice_ids), ("po_number", po_ids),
            ("lr_number", lr_ids), ("amount", amounts), ("gross_amount", gross_amounts)
        ) if len(set(values)) > 1
    ]
    result["amount_basis"] = "labelled_freight_or_taxable_value" if result["amount"] else None
    result.update(gstin_roles(text))
    result["conflicting_fields"].extend(result["gstin_role_conflicts"])
    lr_dates = lr_date_values(text)
    result["lr_date"] = unique(lr_dates)
    if len(lr_dates) > 1:
        result["conflicting_fields"].append("lr_date")
    continuation = invoice_continuation(text)
    if continuation:
        values = continuation_cn_values(text)
        # The explicit continuation header must not contradict another
        # explicitly labelled invoice number printed on the same page.
        result["invoice_number"] = unique(invoice_ids + [continuation["invoice_number"]])
        combined = lr_ids + values
        result["lr_number"] = unique(combined)
        if len(set(combined)) > 1:
            result["conflicting_fields"].append("lr_number")
        result["invoice_continuation"] = continuation
        result["invoice_cn_candidates"] = values
        if len(values) == 1:
            lr_dates += continuation_lr_dates(text, values[0])
            result["lr_date"] = unique(lr_dates)
            if len(set(lr_dates)) > 1:
                result["conflicting_fields"].append("lr_date")
        # Do not substitute table totals for an explicit taxable amount.
    # A word mistaken for a PO/LR is not an identifier.
    for key in ("invoice_number", "po_number", "lr_number"):
        if result[key] and not any(c.isdigit() for c in result[key]):
            result[key] = None
    return result


def lr_values(text):
    # An unpunctuated number may be printed on the same line as the label.
    # Do not take the next OCR line as the value without geometry evidence.
    values = [v for line in text.splitlines() for v in identifier_values(line, SERIAL_LABEL)]
    values += re.findall(r"\b" + SERIAL_LABEL + r"[ \t]+" + IDENTIFIER, text, re.I)
    return sorted({v for v in values if any(c.isdigit() for c in v)})


def lr_fields(text):
    return {"lr_number": unique(lr_values(text))}


def classify(text):
    invoice = bool(re.search(r"\b(?:TAX\s+INVOICE|BILL\s+NO\.?\s*:)", invoice_identity_text(text), re.I))
    headers = sum(bool(re.search(r"(?im)^\s*" + label + r"\s*:", text))
                  for label in ("from", "to", "sent", "subject", "cc"))
    lr = bool(re.search(r"\b(?:LORRY\s+RECEIPT|CONSIGNMENT\s+NOTE|GOODS\s+RECEIPT|SERIAL\s+NO|CONSIGNOR|CONSIGNEE)\b", text, re.I))
    email_header = bool(re.search(r"(?im)^\s*(?:subject|sent|cc)\s*:", text))
    route_form = (
        not email_header and not invoice
        and not re.search(r"(?im)^\s*(?:from|to)\s*:[^\n]*[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text)
        and not re.search(r"(?i)\b(?:forwarded message|original message|reply all)\b", text)
        and re.search(r"(?im)^\s*consignor\s*:[ \t]*[^\n]+", text)
        and re.search(r"(?im)^\s*consignee\s*:[ \t]*[^\n]+", text)
        and re.search(r"\b(?:description|packages|pkgs|gross weight|packing)\b", text, re.I)
        and bool(lr_values(text))
        and re.search(r"(?im)^\s*date\s*:\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b", text)
    )
    titled_docket_form = (
        not email_header and not invoice
        and not re.search(r"(?im)^\s*(?:from|to)\s*:[^\n]*[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text)
        and not re.search(r"(?i)\b(?:forwarded message|original message|reply all)\b", text)
        and re.search(r"(?im)^\s*(?:CONSIGNMENT NOTE|LORRY RECEIPT|GOODS RECEIPT)\s*$", text)
        and re.search(r"(?im)^\s*(?:DOCKET|TRANSPORT DOCKET)\s*(?:NO\.?|NUMBER|#)\s*:?(?:\s*$|[ \t]+[A-Z0-9])", text)
        and re.search(r"(?im)^\s*(?:DRIVER COPY|CONSIGNEE COPY|CONSIGNOR COPY|LORRY COPY|TRUCK COPY|MODVAT COPY)\s*$", text)
        and re.search(r"(?i)\bCONSIGNEE\b", text)
        and re.search(r"(?i)\b(?:FREIGHT DETAILS|FREIGHT MODE|FREIGHT CHARGES|PACKING|ACTUAL WEIGHT|CHARGED WEIGHT)\b", text)
    )
    if route_form or titled_docket_form:
        return "lr"
    if headers >= 2 and (not invoice or email_header):
        return "confirmation_email"
    if not invoice and identifier_values(invoice_identity_text(text), INVOICE_LABEL):
        invoice = bool(re.search(r"\b(?:GSTIN|GST\s+NO|TAXABLE\s+(?:VALUE|AMOUNT)|GRAND\s+TOTAL)\b", text, re.I))
    if (invoice or invoice_continuation(text)) and headers < 2:
        return "invoice"
    if headers < 2 and not invoice and not lr and is_email_footer(text):
        return "email_continuation"
    # Do not equate a generic outward register number with proof of delivery.
    receiving = bool(re.search(r"\b(?:PROOF\s+OF\s+DELIVERY|DELIVERY\s+ACKNOWLEDGEMENT|GOODS\s+RECEIVED|RECEIVED\s+BY\s*:|RECEIVING\s+DATE\s*:)", text, re.I))
    if receiving and not lr and headers < 2:
        return "receiving"
    if lr and headers < 2:
        return "lr"
    return "unknown"


def email_fields(text):
    # Only the current (top) email, not quoted messages below it, supplies
    # sender, reference and affirmative evidence. This is not authentication.
    lines = text.splitlines()
    top = []
    sender_seen = False
    for value in lines:
        if re.match(r"^\s*From\s*:", value, re.I):
            if sender_seen:
                break
            sender_seen = True
        if re.match(r"^\s*On .+ wrote:\s*$", value, re.I) or re.match(r"^\s*-+\s*(?:Original Message|Forwarded message)", value, re.I):
            break
        if re.match(r"^\s*Disclaimer\s*:", value, re.I):
            break
        top.append(value)

    current_text = "\n".join(top)
    def line(label):
        return unique(re.findall(r"(?im)^[ \t]*" + label + r"[ \t]*:[ \t]*([^\r\n]+)", current_text))

    subject = line("subject")
    rate_context = bool(re.search(r"\b(?:RFQ|rate\s+extension|rate\s+approval|quotation)\b", subject or "", re.I))
    if not rate_context:
        rate_context = bool(re.search(r"\brate\s+(?:extension|approval)\b", current_text, re.I))
    approved = [value.strip() for value in top if re.search(
        r"\b(?:approved|confirmed|delivery completed|delivered)\b", value, re.I
    ) and not re.match(r"^\s*(?:From|To|Cc|Subject|Date|Sent)\s*:", value, re.I)]
    negative = bool(re.search(r"\b(?:not|never|pending|reject\w*|disput\w*|cancel\w*|subject to|if|await\w*|unapproved|unconfirmed)\b", current_text, re.I))
    return {
        "sender": line("from"), "recipient": line("to"), "subject": subject,
        "sent_at": line("sent") or line("date"),
        "approval_lines": [] if rate_context else approved,
        "negative_or_conditional": negative,
        "email_purpose": "rate_approval_candidate" if rate_context else "delivery_confirmation_candidate" if approved else "unconfirmed",
        "reference_text": current_text,
        "authenticity": "not_verified",
    }
