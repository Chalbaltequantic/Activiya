"""Geometry-aware extraction from OCR boxes. No vendor or expected database values."""
import re
from statistics import median
from . import fields
from .lr_layout import bounds
from .ocr_engine import text_of
from .parsers.common import normalize_date

DATE = r"(?:\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}-[A-Za-z]{3}-\d{2,4})"


def read_date(raw):
    value = normalize_date(raw)
    if value:
        return value
    from datetime import datetime
    for fmt in ("%d-%b-%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def rows_from_lines(lines):
    if not lines:
        return []
    height = median(max(1, bounds(line)[3]-bounds(line)[1]) for line in lines)
    rows = []
    for line in sorted(lines, key=lambda l: (bounds(l)[1]+bounds(l)[3])/2):
        x1,y1,x2,y2 = bounds(line)
        center = (y1+y2)/2
        if rows and abs(center-rows[-1][0]) < max(3,height*.48):
            rows[-1][1].append(line)
        else:
            rows.append((center,[line]))
    return [sorted(row,key=lambda line: bounds(line)[0]) for _,row in rows]


def read_value(raw, pattern):
    match = re.fullmatch(r"\s*[:#]?\s*" + pattern + r"\s*", raw, re.I)
    if not match:
        return None
    value = match.group(1)
    return value if any(ch.isdigit() for ch in value) else None


def scan_invoice_fields(lines, min_score):
    lines = [line for line in lines if line["score"] >= min_score]
    text = text_of(lines, min_score)
    result = fields.invoice_fields(text)
    candidates = {}
    sources = {}

    def add(key, value, source):
        if value:
            candidates.setdefault(key,set()).add(value)
            sources.setdefault(key,[]).append({"value":value,"method":source})

    # Existing labelled values remain candidates. A conflict must not be
    # resolved by simply picking a different OCR box.
    for key in ("invoice_number","po_number","lr_number","invoice_date","lr_date","amount","gross_amount"):
        add(key,result.get(key),"labelled_text")

    rows = rows_from_lines(lines)
    header_row = None
    for index,row in enumerate(rows):
        texts = [line["text"].strip() for line in row]
        # Date is an invoice header only above the line-item table.
        if any(re.fullmatch(fields.LR_LABEL, t, re.I) for t in texts) and any(
            re.fullmatch(r"(?:FREIGHT|RATE|AMOUNT|VEHICLE|TRUCK|DATE)",t,re.I) for t in texts):
            header_row = index
            break

    label_specs = [
        ("invoice_number", fields.INVOICE_LABEL, fields.IDENTIFIER, lambda v:v),
        ("po_number", fields.PO_LABEL, fields.IDENTIFIER, lambda v:v),
        ("invoice_date", r"(?:BILL\s+|INVOICE\s+)?DATE", "(" + DATE + ")", read_date),
        ("amount", fields.FREIGHT_LABEL + fields.CURRENCY_LABEL, fields.MONEY, fields.amount_value),
        ("gross_amount", r"(?:GRAND\s+TOTAL|TOTAL(?:\s+AMOUNT)?)" + fields.CURRENCY_LABEL, fields.MONEY, fields.amount_value),
    ]
    for ri,row in enumerate(rows):
        for i,line in enumerate(row):
            raw = line["text"].strip()
            for key,label,value_pattern,convert in label_specs:
                if key in ("invoice_number","po_number","invoice_date") and header_row is not None and ri >= header_row:
                    continue
                # Bare standalone date is only accepted in the invoice
                # header, not in a signature or unrelated body row.
                if key == "invoice_date" and re.fullmatch(r"DATE\s*:?",raw,re.I) and header_row is None:
                    continue
                match = re.fullmatch(label+r"\s*[:#]\s*"+value_pattern,raw,re.I)
                if match:
                    add(key,convert(match.group(1)),"label_and_value")
                    continue
                if not re.fullmatch(label+r"\s*[:#]?",raw,re.I):
                    continue
                x1,y1,x2,y2 = bounds(line)
                h = max(1,y2-y1)
                # Nearest bounded same-row value, not arbitrary document
                # search or reuse of a PO/invoice reference from another row.
                if i+1 < len(row):
                    nxt = row[i+1]
                    gap = bounds(nxt)[0]-x2
                    if 0 <= gap <= 10*h:
                        value = read_value(nxt["text"],value_pattern)
                        if value:
                            add(key,convert(value),"right_of_label")
                # A separate line immediately below the label in its column.
                if ri+1 < len(rows):
                    below = []
                    for nxt in rows[ri+1]:
                        a,b,c,d = bounds(nxt)
                        if 0 <= b-y2 <= 1.5*h and abs(a-x1) <= h:
                            value = read_value(nxt["text"],value_pattern)
                            if value:
                                below.append(value)
                    if len(set(below))==1:
                        add(key,convert(below[0]),"below_label")

    # LR and freight table: each cell belongs to a labelled column. Use
    # tokens inside an OCR box (a date and serial may share one box).
    table_amounts = set()
    if header_row is not None:
        header = rows[header_row]
        centers = [(bounds(x)[0]+bounds(x)[2])/2 for x in header]
        def column(pattern):
            for i,line in enumerate(header):
                if re.fullmatch(pattern,line["text"].strip(),re.I):
                    return i
            return None
        lr_col = column(fields.LR_LABEL)
        date_col = column(r"DATE")
        freight_col = column(r"FREIGHT(?:\s+(?:AMOUNT|CHARGES))?")
        def cell_tokens(row,index):
            if index is None:
                return []
            left = (centers[index-1]+centers[index])/2 if index else float("-inf")
            right = (centers[index]+centers[index+1])/2 if index+1<len(centers) else float("inf")
            values = []
            for line in row:
                x1,_,x2,_ = bounds(line)
                raw=line["text"].strip()
                for token in re.finditer(r"\S+",raw):
                    # Proportional token centres allow a merged box such
                    # as '30-11-2026 ABC123' to occupy adjacent columns.
                    x=x1+(x2-x1)*(token.start()+token.end())/(2*max(1,len(raw)))
                    if left <= x < right:
                        values.append(token.group())
            return values
        for row in rows[header_row+1:header_row+8]:
            joined=" ".join(x["text"] for x in row)
            if re.search(r"\b(?:TOTAL|TAXABLE|GRAND TOTAL|PO/INV)\b",joined,re.I):
                break
            dates = [read_date(t) for t in cell_tokens(row,date_col) if re.fullmatch(DATE,t)]
            # Require an explicit data row (date in the date column or a
            # numbered first column); never read customer references below it.
            if not any(dates) and not re.match(r"^\d+\s",joined):
                continue
            lrs=[t for t in cell_tokens(row,lr_col) if re.fullmatch(fields.IDENTIFIER,t,re.I) and any(c.isdigit() for c in t) and not re.fullmatch(DATE,t)]
            for v in lrs:
                add("lr_number",v,"lr_table_column")
            if lrs:
                for v in dates:
                    add("lr_date",v,"date_table_column")
                for t in cell_tokens(row,freight_col):
                    if re.fullmatch(fields.MONEY,t) and "." in t:
                        value=fields.amount_value(t)
                        if value:
                            table_amounts.add(value)
    # A lone 'Total' is not taxable. An explicit freight table value
    # corroborated by the identical total under RCM is sufficient.
    rcm = bool(re.search(r"\b(?:RCM|REVERSE\s+CHARGE)\b",text,re.I))
    if rcm and len(table_amounts)==1 and table_amounts==candidates.get("gross_amount",set()):
        add("amount",next(iter(table_amounts)),"rcm_freight_column_and_total")
    conflicts=set(result.get("conflicting_fields",[]))
    for key,values in candidates.items():
        if len(values)>1:
            conflicts.add(key)
        result[key]=next(iter(values)) if len(values)==1 and key not in conflicts else None
    result["conflicting_fields"]=sorted(conflicts)
    if result.get("amount"):
        if rcm and table_amounts=={result["amount"]} and result.get("gross_amount")==result["amount"]:
            result["amount_basis"]="rcm_freight_column_and_total"
        elif not result.get("amount_basis"):
            result["amount_basis"]="labelled_freight_or_taxable_value"
    else:
        result["amount_basis"]=None
    if not result.get("lr_number"):
        result["lr_date"]=None
    result["geometry_evidence"]=sources
    return result
