"""Common native PDF layout rules based on labels and column positions."""
import re
from .parsers.common import normalize_date
from .spatial_extractor import oriented_native_words
from .fields import amount_value, LR_LABEL, PO_LABEL, IDENTIFIER, FREIGHT_LABEL, CURRENCY_LABEL, CURRENCY_VALUE, MONEY


def rows_from_words(words):
    rows = []
    for word in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        y = (word[1] + word[3]) / 2
        if rows and abs(y - rows[-1][0]) <= 3:
            rows[-1][1].append(word)
        else:
            rows.append((y, [word]))
    return [sorted(row, key=lambda w: w[0]) for _, row in rows]


def row_text(row):
    return " ".join(w[4] for w in row)


def extract_layout(page):
    rows = rows_from_words(oriented_native_words(page))
    fields = {}
    net_values = set()
    gross_values = set()
    for row in rows:
        text = row_text(row)
        net = re.search(r"\b" + FREIGHT_LABEL + CURRENCY_LABEL + r"\s*[:]?\s*" + CURRENCY_VALUE + MONEY + r"\s*$", text, re.I)
        if net:
            net_values.add(amount_value(net.group(1)))
        gross = re.search(r"\bTotal\s+([\d,]+(?:\.\d{1,2})?)\s*$", text, re.I)
        if gross and not re.search(r"\b(?:GST|CGST|SGST|IGST|G\.)\s*Total\b|\bTotal\s+GST\b", text, re.I):
            # Only a row with the standalone total label at the right margin.
            if len(row) >= 2 and row[-2][4].lower() == "total":
                gross_values.add(amount_value(gross.group(1)))
    for key, values in (("amount", net_values), ("gross_amount", gross_values)):
        values.discard(None)
        if len(values) == 1:
            fields[key] = next(iter(values))
        elif len(values) > 1:
            fields.setdefault("conflicting_fields", []).append(key)
    if fields.get("amount"):
        fields["amount_basis"] = "taxable_value"
    for index, row in enumerate(rows):
        header = row_text(row)
        if not re.search(r"\b" + LR_LABEL + r"\s+Inv/PO\s*/?\s*Shipment\s+No\b", header, re.I):
            continue
        candidates = []
        dates = []
        for j in range(index + 1, min(index + 12, len(rows))):
            current = rows[j]
            match = re.match(r"^\d+\s+(\d{1,2}/\d{1,2}/\d{2,4})\s+(\d{3,12})\s+(\d{6,10})\s+([A-Z]{2}\S*)", row_text(current), re.I)
            if not match:
                continue
            lr_value, po_value = match.group(2), match.group(3)
            if len(po_value) < 10 and j + 1 < len(rows):
                # A wrapped PO may continue directly below the same x position.
                po_word = next((w for w in current if w[4] == po_value), None)
                if po_word:
                    continuation = [w[4] for w in rows[j + 1]
                                    if abs(w[0] - po_word[0]) <= 5
                                    and re.fullmatch(r"\d{1,4}", w[4])]
                    if len(continuation) == 1:
                        po_value += continuation[0]
            if len(po_value) == 10:
                candidates.append((lr_value, po_value))
                date = normalize_date(match.group(1))
                if date:
                    dates.append(date)
        if len(set(candidates)) == 1:
            fields["lr_number"], fields["po_number"] = candidates[0]
            if len(set(dates)) == 1:
                fields["lr_date"] = dates[0]
            elif len(set(dates)) > 1:
                fields.setdefault("conflicting_fields", []).append("lr_date")
        elif len(set(candidates)) > 1:
            fields.setdefault("conflicting_fields", []).extend(["lr_number", "po_number"])
        break
    # Other tables may place explicitly named LR and PO columns in any order.
    # The next heading sets the right boundary, so unrelated numbers in
    # other columns are not selected by matching a database value.
    pairs = explicit_table_pairs(rows)
    if len(pairs) == 1:
        lr, po = next(iter(pairs))
        for key, value in (("lr_number", lr), ("po_number", po)):
            if key in fields and fields[key] != value:
                fields.setdefault("conflicting_fields", []).append(key)
                fields.pop(key)
            else:
                fields[key] = value
    elif len(pairs) > 1:
        fields.setdefault("conflicting_fields", []).extend(["lr_number", "po_number"])
        fields.pop("lr_number", None)
        fields.pop("po_number", None)
    if "lr_number" in fields.get("conflicting_fields", []):
        fields.pop("lr_date", None)
        fields.setdefault("conflicting_fields", []).append("lr_date")
    return fields


def explicit_table_pairs(rows):
    """Read LR/PO cells only from a nearby row under explicit column headings."""
    pairs = set()
    for index, row in enumerate(rows):
        header = row_text(row)
        lr = re.search(r"\b" + LR_LABEL + r"(?![A-Z0-9])", header, re.I)
        po = re.search(r"\b" + PO_LABEL + r"(?![A-Z0-9])", header, re.I)
        if not lr or not po or not re.search(r"\b(?:Date|Amount|Freight|Rate|Qty|Truck)\b", header, re.I):
            continue
        # Determine horizontal cell bounds from the actual header words.
        positions = []
        offset = 0
        for word in row:
            positions.append((offset, word))
            offset += len(word[4]) + 1

        def column(match):
            first = next((word for pos, word in positions if pos == match.start()), None)
            following = next((word for pos, word in positions if pos >= match.end()), None)
            if first is None or following is None:
                return None
            return first[0] - 3, following[0] - 3

        lr_column, po_column = column(lr), column(po)
        if not lr_column or not po_column:
            continue

        def cell_value(data, limits):
            tokens = [word[4] for word in data if limits[0] <= word[0] < limits[1]]
            if len(tokens) != 1:
                return None
            value = tokens[0]
            if re.fullmatch(IDENTIFIER, value, re.I) and any(c.isdigit() for c in value):
                return value
            return None

        for data in rows[index + 1:index + 12]:
            text = row_text(data)
            if re.search(r"\b(?:Total|Taxable|GST)\b", text, re.I):
                break
            # Require a date or a clearly numbered data row; not just
            # neighbouring text or a table heading.
            if not re.search(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b", text) and not re.match(r"^\d+\s", text):
                continue
            lr_value = cell_value(data, lr_column)
            po_value = cell_value(data, po_column)
            if lr_value and po_value:
                pairs.add((lr_value, po_value))
    return pairs
