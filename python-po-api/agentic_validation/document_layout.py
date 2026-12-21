"""Document layout recognition from explicit page labels and table structure."""

import re
from .parsers.common import normalize_date

PAGE_HEADER = re.compile(
    r"(?im)^\s*Page\s+(\d+)\s*(?:/|of)\s*(\d+)\s*[-–—:]?\s*"
    r"Invoice\s*(?:No\.?|Number)\s*:\s*([A-Z0-9][A-Z0-9/._-]{2,44})\s*$"
)


def invoice_continuation(text):
    """A page numbered within an invoice is not an independent LR document."""
    matches = PAGE_HEADER.findall(text)
    if len(matches) != 1:
        return None
    current, total, number = matches[0]
    if not 1 < int(current) <= int(total):
        return None
    return {"invoice_number": number, "document_page": int(current), "document_pages": int(total)}


def continuation_rows(text):
    """Extract a LR/CN/GR from an explicit invoice item-table format, not arbitrary numbers."""
    if not invoice_continuation(text):
        return []

    # The known table uses one field per line in native PDF reading order.
    # Require the transport number and date headers, both lane headings, and the final
    # Amount column before searching for a numeric CN followed by a date.
    headers = re.search(r"(?im)^\s*(CN|LR|GR)\s+No\.?\s*\n\s*\1\s+Date\b", text)
    if not headers:
        return []
    remainder = text[headers.start():]
    amount = re.search(r"(?im)^\s*Amount\s*$", remainder)
    if not amount:
        return []
    header = remainder[:amount.end()]
    if not all(re.search(r"(?im)^\s*" + name + r"\s*$", header)
               for name in ("Origin", "Destination", "Rate")):
        return []
    body = remainder[amount.end():]
    matches = re.findall(r"(?m)^\s*(\d{3,20})[ \t]*\n[ \t]*(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})[ \t]*$", body)
    return sorted(set(matches))


def continuation_cn_values(text):
    return sorted({number for number, date in continuation_rows(text)})


def continuation_lr_dates(text, lr_number):
    return sorted({normalized for number, date in continuation_rows(text)
                   if number == lr_number and (normalized := normalize_date(date))})


def is_email_footer(text):
    # Detect the actual boilerplate, not just a word such as "disclaimer".
    normalized = re.sub(r"\s+", " ", text)
    return bool(re.search(
        r"Disclaimer\s*:\s*The information contained in this electronic message",
        normalized, re.I
    ) and re.search(r"(?:trailing messages|intended recipient|confidential)", normalized, re.I))
