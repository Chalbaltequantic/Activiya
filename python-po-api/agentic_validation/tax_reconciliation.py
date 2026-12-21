"""Invoice-only tax evidence and exact arithmetic; no assumed tax rates or DB total."""
from collections import defaultdict
from decimal import Decimal
import re

from . import config, native_rcm, spatial_extractor as spatial

COMPONENTS = ("cgst_amount", "sgst_amount", "igst_amount", "utgst_amount", "cess_amount")
MONEY_KEYS = ("gst_total", *COMPONENTS, "rounding_amount")
TAX_KEYS = (*MONEY_KEYS, "rcm")
COMPONENT_LABEL = re.compile(
    r"(?i)\b(?:(?:ADD\s+|OUTPUT\s*@\s*)?(?P<component>CGST|SGST|IGST|UTGST|CESS)"
    r"(?:\s+(?:TAX\s+)?(?:AMOUNT|AMT|VALUE|PAYABLE))?"
    r"|(?P<total>TOTAL\s+GST(?:\s+AMOUNT)?|GST\s+TOTAL|GST\s+AMOUNT|TOTAL\s+TAX(?:\s+AMOUNT)?))\b")
ROUND_LABEL = re.compile(r"(?i)\b(?:(?P<less>LESS)\s*[:\-]?\s*)?(?:ROUND[\s-]*OFF|ROUNDING)(?:\s+(?:AMOUNT|VALUE|ADJUSTMENT))?\b")
FINAL_LABEL = re.compile(r"(?i)\b(?:NET\s+TOTAL(?:\s+AMOUNT)?|NET\s+INVOICE\s+AMOUNT|NET\s+BILL\s+AMOUNT)\b")
RCM_LABEL = re.compile(r"(?i)\b(?:reverse charge(?: applicable)?(?: in GST)?|(?:GST|tax)(?: is)? payable (?:under|on) (?:RCM|reverse charge)|RCM applicable)(?:\s+or\s+not)?\s*[:\-–]*\s*(yes|no)\b")
RCM_PAYEE = re.compile(r"(?i)\b(?:GST|goods\s*(?:&|and)\s*service\s*tax\s*\(GST\))\s+(?:is\s+)?(?:payable|to be paid)\s+by\s+(?:the\s+)?(?:billed party|service recipient|recipient|consignor/consignee)\s+under\s+(?:RCM|reverse charge)\b")


def paise(value, signed=False):
    # Use the same bounded, canonical decimal representation in PHP.
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    value = str(value).strip()
    if not re.fullmatch(r"-?(?:\d{1,12})(?:\.\d{1,2})?" if signed else r"\d{1,12}(?:\.\d{1,2})?", value):
        return None
    return int(Decimal(value) * 100)


def money(value):
    return f"{Decimal(value) / 100:.2f}"


def direct_money(raw, signed=False):
    # A rate without an independently printed amount is not tax evidence.
    raw = re.sub(r"^\s*[:=]\s*", "", raw).strip()
    raw = re.sub(r"^\s*(?:@\s*)?\(?\s*\d+(?:\.\d+)?\s*%\s*\)?\s*", "", raw).strip()
    raw = re.sub(r"^\s*@\s*", "", raw).strip()
    raw = re.sub(r"^\s*\(\s*(?:₹|INR|RS\.?)\s*\)\s*", "", raw, flags=re.I)
    raw = re.sub(r"^\s*[:=]\s*", "", raw).strip()
    raw = re.sub(r"^\(\s*-\s*\)\s*", "-", raw) if signed else raw
    return spatial.typed(raw, "signed_money" if signed else "money")


def read_rows(rows):
    """Read explicitly labelled row values, not adjacent unlabelled numbers."""
    reads = defaultdict(set)
    for row in rows:
        raw = " ".join(w.text for w in row) if not isinstance(row, str) else row
        matches = list(COMPONENT_LABEL.finditer(raw))
        for i, match in enumerate(matches):
            end = matches[i+1].start() if i+1 < len(matches) else len(raw)
            amount = direct_money(raw[match.end():end])
            if amount is not None:
                key = "gst_total" if match["total"] else match["component"].lower()+"_amount"
                reads[key].add(amount)
        round_match = ROUND_LABEL.search(raw)
        if round_match:
            end = FINAL_LABEL.search(raw, round_match.end())
            val = direct_money(raw[round_match.end():end.start() if end else len(raw)], signed=True)
            if val is not None:
                if round_match["less"] and Decimal(val)>0:
                    val = str(-Decimal(val))
                reads["rounding_amount"].add(val)
        final = FINAL_LABEL.search(raw)
        if final and (val := direct_money(raw[final.end():])) is not None:
            reads["net_total"].add(val)
        for rcm in RCM_LABEL.finditer(raw):
            reads["rcm"].add(rcm[1].lower()=="yes")
        if RCM_PAYEE.search(raw):
            reads["rcm"].add(True)
    if native_rcm.is_rcm("\n".join(" ".join(w.text for w in row) if not isinstance(row,str) else row for row in rows)):
        reads["rcm"].add(True)
    return reads


def summary_tax(rows, reads):
    """Read an HSN/SAC tax summary total only when its labelled column is clear."""
    for i, row in enumerate(rows):
        raw = " ".join(w.text for w in row)
        if not re.search(r"\bHSN\s*/?\s*SAC\b", raw, re.I) or not re.search(r"\btaxable\b", raw, re.I):
            continue
        # The 'Total Tax Amount' header may be split over two rows.
        anchors = []
        for j in range(i,min(i+2,len(rows))):
            for w in rows[j]:
                if spatial.norm(w.text)=="total":
                    anchors.append(w)
        if len(anchors)!=1:
            continue
        anchor = anchors[0]
        if not any(spatial.norm(w.text)=="tax" and w.box[0]>=anchor.box[0]-2*anchor.height
                   for r in rows[i:min(i+2,len(rows))] for w in r):
            continue
        item_values=[]
        for r in rows[i+1:min(i+12,len(rows))]:
            text = " ".join(w.text for w in r)
            amount = [spatial.typed(w.text,"money") for w in r
                      if (w.box[0]+w.box[2])/2 >= anchor.box[0]-anchor.height
                      and spatial.typed(w.text,"money") is not None]
            if re.match(r"(?i)^\s*total\b", text):
                if len(amount)==1 and item_values and sum(Decimal(x) for x in item_values)==Decimal(amount[0]):
                    reads["gst_total"].add(amount[0])
                break
            if re.match(r"^\s*\d{4,8}\b",text):
                if len(amount)!=1:
                    break
                item_values.append(amount[0])
            elif item_values:
                break


def add_spatial(reads, report):
    # Only the explicit spatial extractor's typed per-page readings are used.
    for key in TAX_KEYS:
        val=report.get("fields",{}).get(key)
        if val is not None and (isinstance(val,bool) if key=="rcm" else paise(val,key=="rounding_amount") is not None):
            reads[key].add(val)
    return set(report.get("conflicting_fields",[])) & set(TAX_KEYS)


def native_total_candidates(rows, reads):
    # A generic Total is accepted only where it is the sole value on a
    # summary line immediately followed by an amount-in-words heading.
    # HSN table totals and line-item totals are deliberately excluded.
    for i,row in enumerate(rows[:-1]):
        raw=" ".join(w.text for w in row)
        next_raw=" ".join(w.text for w in rows[i+1])
        if not re.match(r"(?i)^\s*total\s*(?:[:=]|\(\s*rs\.?\s*\))?\s*",raw):
            continue
        if not re.search(r"(?i)\bamount\s+chargeable\s*\(?in\s+words\b",next_raw):
            continue
        rest=re.sub(r"(?i)^\s*total\b\s*", "",raw)
        # Some embedded PDF fonts map the printed rupee glyph to ī.
        rest=re.sub(r"^ī\s*","",rest)
        amount=direct_money(rest)
        if amount is not None:
            reads["printed_total"].add(amount)


def collect(data, path=None):
    """Collect compact evidence from the already-selected invoice pages only.

    Native rows use PDF geometry; scanned rows require original/contrast OCR
    agreement. No model calls, DB inputs or inference from base/gross.
    """
    invoice=data.get("invoice") or {}
    pages=set(invoice.get("source_pages") or [])
    findings=defaultdict(set)
    evidence=[]
    conflicts=set(invoice.get("conflicting_fields") or []) & set(TAX_KEYS)
    doc=None
    if path:
        import pymupdf
        doc=pymupdf.open(path)
    try:
        for detail in data.get("page_details",{}).get("combined_file",[]):
            number=detail.get("page")
            if number not in pages or detail.get("classification")!="invoice":
                continue
            record=defaultdict(set)
            spatial_report=detail.get("spatial_extraction") or {}
            conflicts.update(add_spatial(record,spatial_report))
            if detail.get("ocr_method")=="native_pdf":
                if doc is not None:
                    rows=spatial.rows(spatial.native_words(doc[number-1]))
                    direct=read_rows(rows)
                    summary_tax(rows,direct)
                    native_total_candidates(rows,direct)
                else:
                    direct=read_rows((detail.get("native_text") or "").splitlines())
                for k,values in direct.items():
                    record[k].update(values)
                # The native RCM routine previously required a separately
                # printed summary total equal to the reconciled charge row.
                linked=detail.get("native_rcm_reconciliation") or {}
                if linked.get("method") in ("rcm_native_charge_table_reconciliation","rcm_native_single_freight_row_reconciliation") and paise(linked.get("amount")) is not None:
                    record["printed_total"].add(linked["amount"])
                    record["rcm"].add(True)
            else:
                passes=[]
                for lines in (detail.get("ocr_lines") or [],detail.get("retry_ocr_lines") or []):
                    high=[l for l in lines if l.get("score",0)>=config.MIN_SCORE]
                    rows=spatial.rows(spatial.ocr_words(high,config.MIN_SCORE))
                    passes.append(read_rows(rows))
                for k in set(passes[0])|set(passes[1]):
                    a,b=passes[0].get(k,set()),passes[1].get(k,set())
                    if len(a)>1 or len(b)>1 or (a and b and a!=b):
                        conflicts.add(k)
                    elif a and a==b:
                        record[k].update(a)
            for k,values in record.items():
                findings[k].update(values)
                evidence.append({"page":number,"field":k,"values":sorted(values),"method":"native_label_or_spatial" if detail.get("ocr_method")=="native_pdf" else "two_pass_ocr"})
    finally:
        if doc is not None:
            doc.close()
    conflicts.update(k for k,v in findings.items() if len(v)>1)
    values={key:next(iter(v)) for key,v in findings.items() if len(v)==1 and key not in conflicts}
    # Preserve previously extracted gross total. If missing, recover only
    # independently printed summary/net total evidence. Never invent a total.
    gross=invoice.get("gross_amount")
    source="existing_invoice_gross"
    if not gross and "gross_amount" not in (invoice.get("conflicting_fields") or []):
        candidate=values.get("printed_total")
        if candidate is not None:
            gross=candidate
            source="explicit_invoice_summary"
        elif values.get("net_total") is not None and values.get("rounding_amount") is not None:
            # A labelled net total plus printed rounding is acceptable only
            # when it reconciles and no contradictory gross total exists.
            gross=values["net_total"]
            source="explicit_rounded_net_total"
        if gross is not None:
            invoice["gross_amount"]=gross
    if gross and values.get("printed_total") is not None and gross!=values["printed_total"]:
        conflicts.add("printed_total")
    if gross and values.get("net_total") is not None and gross!=values["net_total"]:
        conflicts.add("net_total")
    invoice["tax_evidence"]={
        "values":{k:v for k,v in values.items() if k in TAX_KEYS},
        "conflicts":sorted(conflicts),"source_pages":sorted(pages),
        "printed_total_source":source if gross else None,"readings":evidence,
    }
    return invoice


def reconcile(invoice, expected_base):
    """Exact paise arithmetic for independently read tax amounts."""
    base=paise(expected_base)
    gross=paise(invoice.get("gross_amount"))
    tax=invoice.get("tax_evidence") or {}
    values=tax.get("values") or {}
    if base is None:
        return False, "Database freight base is missing or invalid."
    if gross is None:
        return False, "Total invoice amount including tax not found or unreadable."
    if not isinstance(values,dict) or tax.get("conflicts"):
        return False, "Conflicting invoice tax or total readings; manual verification required."
    if "rcm" in values and not isinstance(values["rcm"],bool):
        return False, "Invoice reverse-charge status unreadable."
    numbers={}
    for key in MONEY_KEYS:
        if key in values:
            n=paise(values[key],key=="rounding_amount")
            if n is None:
                return False, "Invoice tax or rounding amount unreadable."
            numbers[key]=n
    rounding=numbers.get("rounding_amount",0)
    if abs(rounding)>100:
        return False, "Printed round-off exceeds Rs. 1; manual verification required."
    components=[numbers[k] for k in COMPONENTS if k in numbers]
    tax_total=numbers.get("gst_total")
    if tax_total is not None and components and tax_total!=sum(components):
        return False, "Printed GST total and GST components disagree."
    if tax_total is None:
        tax_total=sum(components) if components else None
    if values.get("rcm") is True:
        if tax_total not in (None,0):
            return False, "Reverse-charge invoice has non-zero printed tax; manual verification required."
        tax_total=0
    if tax_total is None:
        return False, "GST amount not independently readable; no assumption of zero tax."
    if (numbers.get("igst_amount",0)>0 and
        any(numbers.get(k,0)>0 for k in ("cgst_amount","sgst_amount","utgst_amount"))):
        return False, "Mixed GST components require manual verification."
    calculated=base+tax_total+rounding
    if gross!=calculated:
        return False, f"Total amount mismatch: calculated {money(calculated)}, printed {money(gross)}."
    return True, f"Total matched: freight {money(base)} + GST {money(tax_total)} + round-off {money(rounding)} = {money(gross)}."
