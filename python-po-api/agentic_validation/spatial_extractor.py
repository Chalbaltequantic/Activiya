"""Shared, evidence-first label and spatial extraction. No vendor or database inputs."""
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from decimal import Decimal, InvalidOperation
from statistics import median

DICTIONARY = Path(__file__).with_name("field_aliases.json")
RULES = json.loads(DICTIONARY.read_text(encoding="utf-8"))
FIELDS = RULES["fields"]
CORE = ("invoice_number", "invoice_date", "po_number", "lr_number", "lr_date",
        "amount", "gross_amount", "vendor_gstin", "customer_gstin")
if RULES.get("schema_version")!="3.0" or not all(k in FIELDS for k in CORE):
    raise ValueError("Invalid field alias schema")
if any(not isinstance(rule.get("aliases"),list) or not rule["aliases"] or
       any(not isinstance(a,str) or not a.strip() for a in rule["aliases"]) or
       rule.get("type") not in ("identifier","date","money","signed_money","percent","quantity","gstin","boolean","code","text") or
       not set(rule.get("scopes",[]))<= {"invoice","lr","receiving"}
       for rule in FIELDS.values()):
    raise ValueError("Invalid field alias rule")
DATE_FORMATS = ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y",
                "%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y",
                "%d-%b-%Y", "%d-%b-%y", "%d %b %y", "%d %B %y")
GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9/._-]{2,79}")
MONEY = re.compile(r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?")


def norm(value):
    return " ".join(re.findall(r"[a-z0-9]+|[#%]", value.casefold()))


def parse_date(value):
    value = re.sub(r"\s+", " ", value.strip())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def typed(value, kind):
    value = value.strip().strip(":#= ").strip()
    if not value:
        return None
    if kind == "identifier":
        if IDENT.fullmatch(value) and any(c.isdigit() for c in value) and not parse_date(value):
            return value
    elif kind == "date":
        return parse_date(value)
    elif kind in ("money", "signed_money", "percent", "quantity"):
        raw = re.sub(r"^(?:INR|RS\.?|₹)\s*", "", value, flags=re.I)
        raw = re.sub(r"\s*(?:INR|RS\.?|₹|/-)$", "", raw, flags=re.I)
        if kind == "percent":
            raw = raw.removesuffix("%").strip()
        if kind == "quantity":
            raw = re.sub(r"\s*(?:KG|KGS|MT|TONS?|KM|KMS|PCS|BOXES|CASES|PKGS|CFT)$", "", raw, flags=re.I)
        negative = kind == "signed_money" and (raw.startswith("-") or raw.startswith("(") and raw.endswith(")"))
        if negative:
            raw = raw.strip("-() ")
        if MONEY.fullmatch(raw):
            try:
                result = Decimal(raw.replace(",", ""))
                if kind == "percent" and result > 100:
                    return None
                return format((-result if negative else result).quantize(Decimal("0.01")), "f")
            except InvalidOperation:
                return None
    elif kind == "gstin":
        if GSTIN.fullmatch(value.upper()):
            return value.upper()
    elif kind == "boolean":
        if norm(value) in ("yes", "y", "true", "applicable"):
            return True
        if norm(value) in ("no", "n", "false", "not applicable"):
            return False
    elif kind == "code":
        if re.fullmatch(r"[A-Za-z0-9]{2,20}", value):
            return value
    elif kind == "text":
        if len(value) <= 120 and any(c.isalpha() for c in value):
            return value
    return None


@dataclass(frozen=True)
class Word:
    text: str
    box: tuple
    score: float = 1.0
    group: int = 0

    @property
    def height(self):
        return max(1.0, self.box[3]-self.box[1])

    @property
    def center(self):
        return (self.box[1]+self.box[3])/2


def split_word(raw, box, score, group):
    # Native PDF word coordinates are exact; only sub-word separator splits
    # use proportional coordinates, as OCR line words do.
    pattern=r"[^\s:=#]+|[:=#]"
    for match in re.finditer(pattern,raw):
        scale=(box[2]-box[0])/max(1,len(raw))
        token=match.group()
        # Indian freight forms frequently omit the space after "No.".
        # Split only the explicit number-label marker before digits, not
        # dots inside a date, amount or arbitrary invoice identifier.
        attached=re.match(r"(?i)^no\.(?=\d)",token)
        spans=[(0,len(token))]
        if attached:
            spans=[(0,attached.end()),(attached.end(),len(token))]
        for start,stop in spans:
            yield Word(token[start:stop],(box[0]+scale*(match.start()+start),box[1],
                       box[0]+scale*(match.start()+stop),box[3]),score,group)


def native_orientation(page):
    """Normalize a dominant cardinal text direction, not just the PDF rotation flag."""
    directions = {0: 0, 90: 0, 180: 0, 270: 0}
    total = 0
    # No image extraction; use the direction and character count of text lines.
    import pymupdf
    blocks = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
    for block in blocks:
        for line in block.get("lines", []):
            dx, dy = line.get("dir", (1, 0))
            count = sum(len(span.get("text", "").strip()) for span in line.get("spans", []))
            total += count
            angle = math.degrees(math.atan2(dy, dx)) % 360
            cardinal = (round(angle / 90) * 90) % 360
            if abs((angle-cardinal+180) % 360-180) <= 5:
                directions[cardinal] += count
    dominant = max(directions, key=directions.get)
    return dominant if total and directions[dominant] / total >= .75 else 0


def oriented_native_words(page, angle=None):
    """Return PyMuPDF word tuples in normalized reading coordinates."""
    import pymupdf
    angle = native_orientation(page) if angle is None else angle
    words = page.get_text("words")
    if not angle:
        return words
    transform = pymupdf.Matrix(-angle)
    bounds = (page.rect * page.derotation_matrix) * transform
    output = []
    for word in words:
        rect = pymupdf.Rect(word[:4]) * transform
        output.append((rect.x0-bounds.x0, rect.y0-bounds.y0,
                       rect.x1-bounds.x0, rect.y1-bounds.y0, *word[4:]))
    return output


def native_words(page, angle=None):
    return [token for i,w in enumerate(oriented_native_words(page, angle))
            for token in split_word(str(w[4]),tuple(float(x) for x in w[:4]),1.0,i)]


def ocr_words(lines, min_score):
    result = []
    for index, line in enumerate(lines):
        if line.get("score", 0) < min_score:
            continue
        polygon = line.get("polygon") or []
        if len(polygon) < 4:
            continue
        x0, y0 = min(p[0] for p in polygon), min(p[1] for p in polygon)
        x1, y1 = max(p[0] for p in polygon), max(p[1] for p in polygon)
        raw = line.get("text", "")
        # OCR reports a line polygon, not exact per-word geometry. Do not
        # invent column positions for rotated lines; keep direct label text.
        if y1-y0 > 1.4*max(1, x1-x0) and len(raw.split()) > 1:
            result.append(Word(raw, (x0,y0,x1,y1), line["score"], index))
            continue
        result.extend(split_word(raw,(x0,y0,x1,y1),line["score"],index))
    return result


def rows(words):
    result = []
    for word in sorted(words, key=lambda w: (w.center,w.box[0])):
        if result:
            reference = median(w.center for w in result[-1])
            height = median(w.height for w in result[-1])
            if abs(word.center-reference) <= max(2, .45*min(height,word.height)):
                result[-1].append(word)
                continue
        result.append([word])
    return [sorted(row,key=lambda w:w.box[0]) for row in result]


def label_index(role):
    index = {}
    for key, rule in FIELDS.items():
        if role not in rule["scopes"]:
            continue
        forbidden = {norm(a) for a in rule.get("mode_sensitive", [])}
        for alias in rule["aliases"]:
            if norm(alias) in forbidden:
                continue
            index.setdefault(norm(alias),set()).add(key)
    return {label:next(iter(keys)) for label,keys in index.items() if len(keys)==1}


# Maximum label length is derived from the dictionary, not vendor templates.
INDEXES = {role:label_index(role) for role in ("invoice","lr","receiving")}
ALL_INDEX = {}
for role, index in INDEXES.items():
    for label, key in index.items():
        ALL_INDEX.setdefault(label, set()).add(key)
MAX_LABEL_WORDS = max(len(a.split()) for a in ALL_INDEX)+2
MARKERS = {norm(a) for a in RULES["table_markers"]}
TABLE_ALIASES = {norm(a):key for key, aliases in RULES["table_only_aliases"].items() for a in aliases if key!="table_boundary"}
MARKERS.update(norm(a) for aliases in RULES["table_only_aliases"].values() for a in aliases)
CONTEXTUAL_DATES = {norm(a) for a in RULES["contextual_aliases"]["invoice_date"]}


def labels(row, role):
    """Return actual matched label spans; never use the full row as anchor."""
    result = []
    index = INDEXES[role]
    i = 0
    while i < len(row):
        best = None
        joined = ""
        for j in range(i,min(len(row),i+MAX_LABEL_WORDS)):
            if j>i and row[j].box[0]-row[j-1].box[2]>3*max(row[j].height,row[j-1].height):
                break
            joined += (" " if joined else "")+row[j].text
            label = norm(joined)
            if label in ALL_INDEX or label in MARKERS or (role=="invoice" and label in CONTEXTUAL_DATES):
                # Out-of-scope or ambiguous labels are barriers, not fields.
                best = (i,j+1,index.get(label),joined)
        if best:
            result.append(best)
            i = best[1]
        else:
            i += 1
    return result


def union_box(words):
    return [round(min(w.box[0] for w in words),2),round(min(w.box[1] for w in words),2),
            round(max(w.box[2] for w in words),2),round(max(w.box[3] for w in words),2)]


def values_from_words(words, field):
    if not words:
        return None
    # Full bounded cell/value only. Never extract a numeric substring from
    # an identifier, date, tax rate or unrelated mixed value.
    return typed(" ".join(w.text for w in words),FIELDS[field]["type"])


def join_wrapped_labels(table_rows, role, taxable_gap=.65, taxable_only=False):
    """Join adjacent label fragments only when the combined alias is known."""
    index=INDEXES[role]
    for ri in range(len(table_rows)-1):
        upper=table_rows[ri]
        lower=table_rows[ri+1]
        used=set()
        replacement=[]
        moved=[]
        upper_covered={i for start,end,key,_ in labels(upper,role) if key for i in range(start,end)}
        lower_covered={i for start,end,key,_ in labels(lower,role) if key for i in range(start,end)}
        for ai,a in enumerate(upper):
            choices=[]
            if ai not in upper_covered and not any(c.isdigit() for c in a.text):
                for j,b in enumerate(lower):
                    if j in used or j in lower_covered or any(c.isdigit() for c in b.text):
                        continue
                    label=norm(a.text+" "+b.text)
                    if label not in index or label==norm(a.text):
                        continue
                    if taxable_only and label not in ("taxable value", "taxable amount"):
                        continue
                    horizontal=min(a.box[2],b.box[2])-max(a.box[0],b.box[0])
                    if horizontal<.45*min(a.box[2]-a.box[0],b.box[2]-b.box[0]):
                        continue
                    # Native tax tables often use slightly more leading
                    # between "Taxable" and "Value". Relax only this explicit
                    # semantic label, not arbitrary adjacent text.
                    gap_limit=taxable_gap if index[label]=="amount" else .4
                    if -.25*a.height<=b.box[1]-a.box[3]<=gap_limit*a.height:
                        choices.append((j,b))
            if len(choices)==1:
                j,b=choices[0]
                used.add(j)
                joined = Word(a.text+" "+b.text,tuple(union_box([a,b])),min(a.score,b.score),a.group)
                # A multi-line column belongs to the row with the other
                # transport headers, rather than automatically to the top row.
                lower_keys = {key for _,_,key,_ in labels(lower,role) if key}
                upper_keys = {key for _,_,key,_ in labels(upper,role) if key}
                if len(lower_keys) > len(upper_keys) and lower_keys.intersection({"lr_number","po_number"}):
                    moved.append(joined)
                else:
                    replacement.append(joined)
            else:
                replacement.append(a)
        table_rows[ri]=replacement
        table_rows[ri+1]=sorted([b for j,b in enumerate(lower) if j not in used]+moved, key=lambda w:w.box[0])
    return [row for row in table_rows if row]


def tax_summary_candidates(table_rows, recognized, add, minimum_score=0, explicit_taxable=False):
    """Read an explicit HSN/SAC taxable column only with a reconciled total."""
    covered = set()
    for ri,row in enumerate(table_rows):
        spans = recognized[ri]
        fields = {key for _,_,key,_ in spans}
        if "amount" not in fields or "sac_code" not in fields:
            continue
        targets = [(a,b,label) for a,b,key,label in spans if key=="amount"]
        if len(targets)!=1 or any(key in ("lr_number","po_number","invoice_number") for key in fields):
            continue
        a,b,label = targets[0]
        if explicit_taxable and norm(label) not in ("taxable value", "taxable amount"):
            continue
        anchor = row[a:b]
        h = median(w.height for w in anchor)
        left = anchor[0].box[0]-.5*h
        # Tax headers may be spread over adjacent lines. Their starts are
        # boundaries, not candidates for taxable amount.
        header_rows = [ri]
        for adjacent in (ri-1,ri+1):
            if 0<=adjacent<len(table_rows) and abs(median(w.center for w in table_rows[adjacent])-median(w.center for w in row))<=1.6*h:
                candidate = table_rows[adjacent]
                tax_header = any(key in ("amount","gst_total","rate","sac_code")
                                 or norm(raw) in ("cgst","sgst","igst","utgst","cess","tax","rate","amount","total")
                                 for _,_,key,raw in recognized[adjacent])
                if tax_header and not any(any(ch.isdigit() for ch in w.text) for w in candidate):
                    header_rows.append(adjacent)
        if any(w.score < minimum_score for j in header_rows for w in table_rows[j]):
            continue
        headers = [(table_rows[j][sa],key,norm(raw)) for j in header_rows
                   for sa,sb,key,raw in recognized[j]]
        if not any(key=="gst_total" or raw in ("gst","cgst","sgst","igst","utgst","cess","tax","tax amount")
                   for _,key,raw in headers):
            continue
        # The HSN column must precede taxable value.
        if not any(key=="sac_code" and w.box[0]<left for w,key,_ in headers):
            continue
        boundaries = [w.box[0]-.4*h for w,_,_ in headers if w.box[0]>=anchor[-1].box[2]+.2*h]
        right = min(boundaries,default=anchor[-1].box[2]+2*h)
        reads=[]
        data_rows=[]
        after=max(header_rows)
        for di in range(after+1,min(after+13,len(table_rows))):
            current=table_rows[di]
            if any(w.score < minimum_score for w in current):
                break
            if min(w.center for w in current)-max(w.center for w in table_rows[di-1])>3*h:
                break
            cell=[w for w in current if left <= (w.box[0]+w.box[2])/2 < right]
            value=values_from_words(cell,"amount")
            is_total=any(norm(raw)=="total" and current[sa].box[0]<left
                         for sa,sb,_,raw in recognized[di])
            if is_total:
                if reads and value is not None and sum(Decimal(v) for v in reads)==Decimal(value):
                    add("amount",value,label,anchor,cell,"hsn_taxable_summary_total")
                    covered.update(header_rows+data_rows+[di])
                break
            # Only actual HSN/SAC detail rows are counted. A rate, tax total,
            # or random amount near the anchor cannot qualify as a data row.
            if not value or not any(w.box[0]<left and re.fullmatch(r"\d{4,8}",w.text)
                                    for w in current):
                break
            reads.append(value)
            data_rows.append(di)
    return covered


def spatial_fields(words, role, source, minimum_value_score=0):
    table_rows = rows(words)
    if source.startswith("native_pdf"):
        table_rows=join_wrapped_labels(table_rows,role)
    hits = {}
    def add(field, value, label, anchor, evidence, method):
        if value is None or min(w.score for w in evidence)<minimum_value_score:
            return
        hits.setdefault(field,[]).append({
            "value":value,"label":label,"method":method,"source":source,
            "label_box":union_box(anchor),"value_box":union_box(evidence),
            "score":round(min(w.score for w in anchor+evidence),4)})
    recognized = [labels(row,role) for row in table_rows]
    table_covered = tax_summary_candidates(table_rows, recognized, add) if role=="invoice" and source.startswith("native_pdf") else set()
    if role=="invoice" and source=="ocr_pixels":
        # Reuse the HSN/SAC summary rule for OCR, without changing general
        # OCR geometry or loosening the native-PDF rules. The wrapped label
        # may have wider leading in a raster scan. Keep all ordinary rows
        # untouched; the normal two-pass consensus compares these readings.
        summary_rows = join_wrapped_labels([list(row) for row in table_rows],
                                           role, taxable_gap=1.3, taxable_only=True)
        summary_labels = [labels(row, role) for row in summary_rows]
        tax_summary_candidates(summary_rows, summary_labels, add,
                               minimum_score=minimum_value_score, explicit_taxable=True)
    for ri, row in enumerate(table_rows):
        if ri in table_covered:
            continue
        spans = recognized[ri]
        typed_headers = {span[2] for span in spans if span[2]}
        # Require distinct column headings and a transport identifier in a
        # table, not a pair of unrelated key/value labels in a header.
        if len(spans)<3 or not typed_headers.intersection({"po_number","lr_number"}) or len(typed_headers)<2:
            continue
        occupied = {i for a,b,_,_ in spans for i in range(a,b)}
        if any(i not in occupied and re.search(r"\d",w.text) and "%" not in w.text for i,w in enumerate(row)):
            continue
        table_covered.add(ri)
        # Even an unrecognized header is a column boundary, not a value.
        spans = sorted(spans + [(i,i+1,None,w.text) for i,w in enumerate(row) if i not in occupied], key=lambda x:x[0])
        # Column starts are distinct anchors. Mid-gap boundaries allow
        # values centred or right-aligned within their column.
        bounds = [row[a].box[0] for a,_,_,_ in spans]
        found_data=False
        for di in range(ri+1,min(ri+9,len(table_rows))):
            data = table_rows[di]
            if not data or recognized[di] and any(x[2] in ("amount","subtotal","gross_amount","net_payable","gst_total") or (found_data and x[2]=="invoice_number") or norm(x[3])=="total" for x in recognized[di]):
                break
            if found_data and any(x[2] in ("consignor","consignee","customer_name","vendor_name","customer_invoice_number") for x in recognized[di]):
                break
            if not any(any(c.isdigit() for c in w.text) for w in data):
                if found_data:
                    break
                continue
            if min(w.center for w in data)-max(w.center for w in table_rows[di-1])>4*median(w.height for w in row):
                break
            cells = {}
            for i,(a,b,key,label) in enumerate(spans):
                if role=="invoice" and "lr_number" in typed_headers:
                    # Invoice No in a freight line-item table means a goods
                    # invoice reference, not the issuer freight bill number.
                    key=TABLE_ALIASES.get(norm(label),key)
                    if key=="invoice_number":
                        key="customer_invoice_number"
                if not key or FIELDS[key]["type"]=="text":
                    continue
                left = bounds[i]-.4*row[a].height
                right = bounds[i+1]-.4*row[a].height if i+1<len(bounds) else row[b-1].box[2]+5*row[a].height
                cell = [w for w in data if left <= (w.box[0]+w.box[2])/2 < right]
                value = values_from_words(cell,key)
                if value is None and FIELDS[key]["type"]=="identifier" and len(cell)>1:
                    # Wrapped headers may have an unrecognized neighbouring
                    # heading. A single value directly overlapping the actual
                    # label is safe only when no second valid value overlaps.
                    aligned=[w for w in cell if min(w.box[2],row[b-1].box[2])-max(w.box[0],row[a].box[0]) >= .5*min(w.box[2]-w.box[0],row[b-1].box[2]-row[a].box[0])]
                    if len(aligned)==1:
                        value=values_from_words(aligned,key)
                        cell=aligned
                if value is not None:
                    cells[key]=(value,label,row[a:b],cell)
            if not any(key in cells for key in ("lr_number","po_number")):
                if found_data:
                    break
                continue
            found_data=True
            table_covered.add(di)
            for key,(value,label,anchor,cell) in cells.items():
                add(key,value,label,anchor,cell,"table_column")
    for ri,row in enumerate(table_rows):
        if ri in table_covered:
            continue
        spans = recognized[ri]
        for i,(a,b,key,label) in enumerate(spans):
            if not key:
                continue
            anchor = row[a:b]
            h=median(w.height for w in anchor)
            x=anchor[-1].box[2]
            end=spans[i+1][0] if i+1<len(spans) else len(row)
            if key=="rcm" and end<len(row) and norm(row[end].text)=="no":
                end+=1
            right=[]
            for w in row[b:end]:
                # A labelled summary row may put its sole numeric value
                # at the far right; do not cross other labelled fields.
                max_gap=24*h if key in ("amount","subtotal","gross_amount","net_payable","gst_total") and i==len(spans)-1 and len(row[b:end])<=2 else 6*h
                if w.box[0]-x>max_gap:
                    break
                if right and w.box[0]-right[-1].box[2]>2.5*h:
                    break
                right.append(w)
                x=w.box[2]
                if len(right)>=12:
                    break
            # Remove standalone separators but preserve identifier punctuation.
            right=[w for w in right if w.text.strip() not in (":","#","=","-")]
            value=values_from_words(right,key)
            if value is not None:
                add(key,value,label,anchor,right,"right_of_label")
                continue
            # Small-font boxed headers may align the single issuer ID/date
            # far to the right. Require an explicit separator next to the
            # label and a fully typed, bounded value with no other words.
            # Never extend this rule to PO/LR or arbitrary numeric columns.
            if source.startswith("native_pdf") and key in ("invoice_number","invoice_date"):
                tail=row[b:end]
                # Longest alias matching may absorb ":-" as two
                # punctuation tokens. A dash alone is not a delimiter.
                trailing=[]
                for token in reversed(anchor):
                    if token.text not in (":","=","#","-"):
                        break
                    trailing.append(token)
                delimiter=anchor[-1] if any(w.text in (":","=","#") for w in trailing) else None
                supplied=tail
                if delimiter is None and tail and tail[0].text in (":","=","#") and 0<=tail[0].box[0]-anchor[-1].box[2]<=2*h:
                    delimiter=tail[0]
                    supplied=tail[1:]
                    if supplied and supplied[0].text=="-" and 0<=supplied[0].box[0]-delimiter.box[2]<=h:
                        delimiter=supplied[0]
                        supplied=supplied[1:]
                if delimiter is not None and supplied:
                    far=values_from_words(supplied,key)
                    continuous=all(-.1*h<=current.box[0]-previous.box[2]<=2.5*h
                                   for previous,current in zip(supplied,supplied[1:]))
                    if far is not None and continuous and 0<=supplied[0].box[0]-delimiter.box[2]<=12*h:
                        add(key,far,label,anchor,supplied,"delimited_spaced_header")
                        continue
            if right or ri+1>=len(table_rows) or ri+1 in table_covered:
                continue
            below=table_rows[ri+1]
            left=anchor[0].box[0]
            end_x=anchor[-1].box[2]+2*h
            if i+1<len(spans):
                end_x=min(end_x,row[spans[i+1][0]].box[0]-.4*h)
            if any(below[a].box[0] < end_x and below[b-1].box[2] > left-.5*h
                   for a,b,_,_ in recognized[ri+1]):
                continue
            cell=[w for w in below if left-.5*h<=w.box[0]<end_x and
                  0<=w.box[1]-anchor[-1].box[3]<=1.6*h]
            value=values_from_words(cell,key)
            if value is not None:
                add(key,value,label,anchor,cell,"below_label")

    # A wrapped label such as Invoice / Date may appear in two adjacent
    # lines, with the date printed beside either line. Require both words,
    # a nearby standalone date and no line-item table at that position.
    if role=="invoice":
        for ri,row in enumerate(table_rows[:-1]):
            if ri in table_covered:
                continue
            for a in row:
                if norm(a.text) not in ("invoice","inv","bill"):
                    continue
                for b in table_rows[ri+1]:
                    if norm(b.text) not in ("date","dt") or abs(a.box[0]-b.box[0])>.5*a.height or not -.4*a.height<=b.box[1]-a.box[3]<=a.height:
                        continue
                    for w in row:
                        gap=w.box[0]-a.box[2]
                        date=typed(w.text,"date")
                        if date and 0<=gap<=9*a.height:
                            add("invoice_date",date,a.text+" "+b.text,[a,b],[w],"wrapped_label")
    # A bare "Dated"/"Date"/"Dt" label is contextual, not a global
    # invoice-date alias. In boxed headers the invoice number and its date
    # occupy adjacent cells; another Dated label may refer to a buyer order.
    if role=="invoice":
        for ri,row in enumerate(table_rows):
            if ri in table_covered:
                continue
            spans=recognized[ri]
            for i,(a,b,key,label) in enumerate(spans):
                if key is not None or norm(label) not in CONTEXTUAL_DATES or i==0:
                    continue
                pa,pb,pk,_=spans[i-1]
                # Only an explicit adjacent issuer invoice-number label
                # qualifies. Do not infer from PO, LR or delivery labels.
                if pk!="invoice_number" or i!=1:
                    continue
                inv_anchor=row[pa:pb]
                anchor=row[a:b]
                h=median(w.height for w in anchor)
                # Require evidence for the paired invoice number itself,
                # in the left cell on this row or directly underneath.
                potential=[w for w in row[pb:a] if w.text.strip() not in (":","#","=","-")]
                invoice_id=values_from_words(potential,"invoice_number")
                paired=potential
                below=table_rows[ri+1] if ri+1<len(table_rows) and ri+1 not in table_covered else []
                if not invoice_id and not potential and below:
                    left=inv_anchor[0].box[0]
                    end_left=anchor[0].box[0]-.4*h
                    blocked=any(below[sa].box[0]<end_left and below[sb-1].box[2]>left-.5*h
                                for sa,sb,_,_ in recognized[ri+1])
                    paired=[] if blocked else [w for w in below if left-.5*h<=w.box[0]<end_left
                            and 0<=w.box[1]-inv_anchor[-1].box[3]<=1.6*h]
                    # A left cell can span a wide column; type-check all its words.
                    invoice_id=values_from_words(paired,"invoice_number")
                if not invoice_id or not paired or min(w.score for w in paired)<minimum_value_score:
                    continue
                end=spans[i+1][0] if i+1<len(spans) else len(row)
                right=[w for w in row[b:end] if w.text.strip() not in (":","#","=","-")]
                value=values_from_words(right,"invoice_date")
                if value is not None and right[0].box[0]-anchor[-1].box[2]<=6*h:
                    add("invoice_date",value,label,anchor,right,"invoice_header_paired_date")
                    continue
                if right or not below:
                    continue
                left=anchor[0].box[0]
                end_x=anchor[-1].box[2]+4*h
                if i+1<len(spans):
                    end_x=min(end_x,row[spans[i+1][0]].box[0]-.4*h)
                if any(below[sa].box[0]<end_x and below[sb-1].box[2]>left-.5*h
                       for sa,sb,_,_ in recognized[ri+1]):
                    continue
                cell=[w for w in below if left-.5*h<=w.box[0]<end_x
                      and 0<=w.box[1]-anchor[-1].box[3]<=1.6*h]
                value=values_from_words(cell,"invoice_date")
                if value is not None:
                    add("invoice_date",value,label,anchor,cell,"invoice_header_paired_date")
    # A standalone Date in the same vertical header column immediately below
    # an explicitly read issuer invoice number. Never use a PO/LR date here.
    if role == "invoice":
        for ri,row in enumerate(table_rows):
            if ri in table_covered:
                continue
            for ai,(a,b,key,label) in enumerate(recognized[ri]):
                if key is not None or norm(label) not in CONTEXTUAL_DATES:
                    continue
                anchor = row[a:b]
                h = median(w.height for w in anchor)
                start = anchor[0].box[0]
                right_bound = row[recognized[ri][ai+1][0]].box[0] if ai+1<len(recognized[ri]) else start+12*h
                right = [w for w in row[b:] if w.box[0]<right_bound and w.text.strip() not in (":","#","=","-")]
                value = values_from_words(right,"invoice_date")
                if value is None or right[0].box[0]-anchor[-1].box[2]>3*h:
                    continue
                paired = []
                for hit in hits.get("invoice_number",[]):
                    if hit["method"]!="right_of_label":
                        continue
                    box=hit["label_box"]
                    # Adjacent invoice-number labels such as Bill No / Invoice
                    # No can start before the date anchor.
                    if not 0<=anchor[0].box[1]-box[3]<=1.6*h:
                        continue
                    if not start-1.2*h<=box[0]<=anchor[-1].box[2]+2.5*h:
                        continue
                    # The value must be on the invoice number row, nearby.
                    if abs(hit["value_box"][1]-box[1])>h:
                        continue
                    paired.append(hit)
                if len({hit["value"] for hit in paired})==1:
                    add("invoice_date",value,label,anchor,right,"invoice_header_stacked_date")

    # Resolve only a unique typed value. No fuzzy ID matching.
    extracted,conflicts={},[]
    for field, readings in hits.items():
        distinct={r["value"] for r in readings}
        if len(distinct)==1:
            extracted[field]=next(iter(distinct))
        else:
            extracted[field]=None
            conflicts.append(field)
    # A subtotal is only a taxable freight candidate when the sole
    # freight column agrees and labelled GST amounts bridge the difference.
    # Tax summary rows may have rates in parentheses.
    if role=="invoice" and "amount" not in extracted:
        tax_values={}
        for row in table_rows:
            raw=" ".join(w.text for w in row)
            match=re.fullmatch(r"\s*(CGST|SGST|IGST|UTGST|CESS)\s*(?:\(\s*\d+(?:\.\d+)?\s*%\s*\)|@\s*\d+(?:\.\d+)?\s*%)?\s*[:=]?\s*([\d,]+(?:\.\d{1,2})?)\s*",raw,re.I)
            if match and min(w.score for w in row)>=minimum_value_score:
                val=typed(match[2],"money")
                if val is not None:
                    tax_values.setdefault(match[1].upper(),set()).add(val)
        subtotal=extracted.get("subtotal")
        freight=extracted.get("freight_charge")
        gross=extracted.get("gross_amount")
        if subtotal and freight==subtotal and gross and tax_values and all(len(v)==1 for v in tax_values.values()):
            tax=sum(Decimal(next(iter(v))) for v in tax_values.values())
            if Decimal(subtotal)+tax==Decimal(gross) and tax>0:
                extracted["amount"]=subtotal
                hits["amount"]=[dict(r,method="freight_subtotal_tax_reconciliation") for r in hits["subtotal"]+hits["freight_charge"]]
    return {"fields":extracted,"conflicting_fields":sorted(conflicts),"evidence":hits}


def parse_native(page,role="invoice"):
    angle = native_orientation(page)
    source = "native_pdf_oriented_points" if angle else "native_pdf_points"
    result = spatial_fields(native_words(page, angle),role,source)
    result["native_text_rotation_degrees"] = angle
    return result


def parse_ocr(lines,min_score,role="invoice"):
    # Retain a direct reading even when a rotated OCR polygon cannot be
    # sensibly tokenized horizontally. Only an explicit full-line label.
    result=spatial_fields(ocr_words(lines,max(0,min_score-.05)),role,"ocr_pixels",min_score)
    index=INDEXES[role]
    for line in lines:
        if line.get("score",0)<min_score:
            continue
        raw=line.get("text","").strip()
        for split in re.finditer(r"[:#=]\s*|\s+",raw):
            label=norm(raw[:split.start()])
            field=index.get(label)
            if field is None:
                continue
            # If a longer recognized label starts here, don't truncate it.
            remainder=raw[split.end():]
            if any(norm(raw).startswith(k+" ") and len(k)>len(label) for k in ALL_INDEX if k.startswith(label+" ")):
                continue
            value=typed(remainder,FIELDS[field]["type"])
            if value is None:
                continue
            p=line.get("polygon") or []
            if not p:
                continue
            box=[min(v[0] for v in p),min(v[1] for v in p),max(v[0] for v in p),max(v[1] for v in p)]
            result["evidence"].setdefault(field,[]).append({
                "value":value,"label":raw[:split.start()],"method":"labelled_ocr_line",
                "source":"ocr_pixels","label_box":box,"value_box":box,"score":line["score"]})
            break
    for key,readings in result["evidence"].items():
        values={r["value"] for r in readings}
        if len(values)==1:
            result["fields"][key]=next(iter(values))
        else:
            result["fields"][key]=None
            result["conflicting_fields"].append(key)
    result["conflicting_fields"]=sorted(set(result["conflicting_fields"]))
    return result


def consensus(first,second):
    fields={}
    conflicts=set(first["conflicting_fields"])|set(second["conflicting_fields"])
    for key,a in first["fields"].items():
        b=second["fields"].get(key)
        if a is not None and b is not None:
            if a==b and key not in conflicts:
                fields[key]=a
            elif a!=b:
                conflicts.add(key)
    return {"fields":fields,"conflicting_fields":sorted(conflicts),
            "evidence":{key:first["evidence"].get(key,[])+second["evidence"].get(key,[]) for key in fields},
            "passes":[first,second]}


def enrich(data, detail, spatial, warnings):
    """Add independent readings; do not silently choose between disagreements."""
    detail["spatial_extraction"]=spatial
    conflicts=set(data.get("conflicting_fields",[]))|set(detail.get("conflicting_fields",[]))
    data["additional_fields"]={k:v for k,v in spatial["fields"].items() if k not in CORE}
    # An invoice number that originates only from an explicitly labelled
    # customer goods invoice is not a freight invoice number.
    customer_ref=spatial["fields"].get("customer_invoice_number")
    if customer_ref and data.get("invoice_number")==customer_ref and not spatial["fields"].get("invoice_number"):
        conflicts.add("invoice_number")
    for key in CORE:
        value=spatial["fields"].get(key)
        if key in conflicts:
            continue
        # A weak or unresolved alias is diagnostic, not a reason to replace
        # a previously validated baseline field. A unique conflicting strong
        # value is surfaced and blocked instead.
        if value is None:
            if key in spatial["conflicting_fields"]:
                conflicts.add(key)
            continue
        if data.get(key) and data[key]!=value:
            conflicts.add(key)
        elif not data.get(key):
            data[key]=value
            if key=="amount":
                data["amount_basis"]=("freight_subtotal_tax_reconciliation" if any(r.get("method")=="freight_subtotal_tax_reconciliation" for r in spatial["evidence"].get(key,[])) else "spatial_taxable_value")
    if spatial["fields"].get("rcm") is False and data.get("amount_basis")=="rcm_freight_column_and_total":
        if spatial["fields"].get("amount")==data.get("amount"):
            data["amount_basis"]="spatial_taxable_value"
        else:
            conflicts.add("amount")
    for key in sorted(conflicts):
        if key in CORE:
            data[key]=None
            if key not in detail.get("conflicting_fields",[]):
                warnings.append(f"Page {detail['page']}: conflicting {key}; review spatial evidence")
    if not data.get("amount"):
        data["amount_basis"]=None
    if not data.get("lr_number"):
        data["lr_date"]=None
    data["conflicting_fields"]=sorted(conflicts)
    detail["conflicting_fields"]=sorted(conflicts)
    return data


def classify_aliases(text, previous):
    """Use corroborated document cues; invoice and LR references alone are insufficient."""
    normalized = " " + norm(text) + " "

    def present(alias):
        return " " + norm(alias) + " " in normalized

    def any_alias(aliases):
        return any(present(a) for a in aliases)

    titles = RULES["document_titles"]
    route = RULES["routing_cues"]
    # Real email headers outrank references inside quoted transport documents.
    email_context = bool(re.search(r"(?im)^\s*(?:sent|subject|cc|bcc)\s*:", text)
                         or re.search(r"(?im)^\s*(?:from|to)\s*:[ \t]*[^\n]*[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text)
                         or any_alias(route["email_context"]))
    if previous in ("email_continuation", "receiving", "lr_reverse") or email_context:
        return previous
    strong_invoice = (
        any_alias(route["explicit_invoice_identifiers"])
        and any_alias(FIELDS["invoice_date"]["aliases"])
        and any_alias(FIELDS["unassigned_gstin"]["aliases"])
        and any_alias(route["invoice_tax_context"])
        and not any_alias(titles["lr"])
    )
    if previous in ("unknown", "lr") and strong_invoice:
        return "invoice"
    if previous == "invoice":
        return previous
    if previous == "unknown" and any_alias(
        a for a in titles["invoice"] if a not in ("Debit Note", "Credit Note")
    ):
        if any_alias(FIELDS["invoice_number"]["aliases"]) and (
            any_alias(FIELDS["amount"]["aliases"]) or
            any_alias(FIELDS["unassigned_gstin"]["aliases"])
        ):
            return "invoice"

    # From/To can be route fields, not email headers. Require multiple
    # independent transport-form cues before routing an ambiguous page to LR.
    lr_aliases = [a for a in FIELDS["lr_number"]["aliases"]
                  if norm(a) not in {norm(x) for x in FIELDS["lr_number"].get("mode_sensitive", [])}]
    groups = {key: any_alias(aliases) for key, aliases in route["lr_form_groups"].items()}
    dated_form = any_alias(FIELDS["lr_date"]["aliases"]) and sum(groups.values()) >= 3
    complete_form = all(groups.values()) and present("consignor") and present("consignee")
    if previous in ("unknown", "confirmation_email") and any_alias(lr_aliases):
        if not any_alias(titles["invoice"]) and (dated_form or complete_form):
            return "lr"
        if previous == "unknown" and any_alias(titles["lr"]) and (
            any_alias(("consignor", "consignee", "description", "vehicle", "goods", "delivery"))
        ):
            return "lr"
    return previous


def lr_alias_candidate(lines, min_score, baseline, role):
    if role!="lr" or baseline.get("lr_number") or str(baseline.get("method", "")).startswith("ambiguous"):
        return baseline
    found=parse_ocr(lines,min_score,"lr")
    value=found["fields"].get("lr_number")
    if "lr_number" in found["conflicting_fields"]:
        return {"lr_number": None, "method": "ambiguous_spatial_alias", "role_hint": "lr"}
    if value and "lr_number" not in found["conflicting_fields"]:
        return {"lr_number":value,"method":"spatial_alias","role_hint":"lr",
                "alias_evidence":found["evidence"].get("lr_number",[])}
    return baseline


def is_lr_reverse(text, candidate):
    """Recognize legal reverse-side text without pretending it is an LR."""
    if candidate.get("lr_number"):
        return False
    normalized = " "+norm(text)+" "
    titles=RULES["document_titles"]["lr_reverse"]
    clauses=RULES["lr_reverse_clause_aliases"]
    groups = RULES.get("lr_reverse_legal_groups", [])
    legal_hits = sum(any(" "+norm(a)+" " in normalized for a in group) for group in groups)
    prose_lines = sum(len(line.split()) >= 8 for line in text.splitlines())
    if legal_hits >= 4 and prose_lines >= 6:
        return True
    return (any(" "+norm(a)+" " in normalized for a in titles)
            and sum(" "+norm(a)+" " in normalized for a in clauses)>=2
            and not any(" "+norm(a)+" " in normalized for a in
                        ("consignor name","consignee name","docket no","lr no","cn no","consignment note no")))
