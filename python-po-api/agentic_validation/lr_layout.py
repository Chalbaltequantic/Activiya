"""Local LR layout evidence: label and number can be separate OCR boxes."""
import re

from . import fields
from .ocr_engine import text_of


def bounds(line):
    points = line["polygon"]
    return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points))


def labelled_line_candidate(lines, direct, min_score):
    if direct:
        found = []
        for line in lines:
            if line["score"] < min_score:
                continue
            if fields.lr_fields(line["text"])["lr_number"] != direct:
                continue
            box = bounds(line)
            if box[2] - box[0] >= 20 and box[3] - box[1] >= 5:
                found.append((line, box))
        if found:
            line, box = max(found, key=lambda item: item[0]["score"])
            return {"lr_number": direct, "method": "labelled_line_geometry",
                    "number_box": box, "number_score": line["score"]}
    return {"lr_number": direct, "method": "labelled_text"}



def split_prefix_candidate(lines, min_score):
    """Read a labelled alphabetic prefix and adjacent numeric serial together."""
    found = []
    label_pattern = r"(?:SR\.?\s*NO\.?|"+fields.SERIAL_LABEL+r")\s*[:#]?\s*([A-Z]{1,8})"
    for label in lines:
        match = re.fullmatch(label_pattern,label["text"].strip(),re.I)
        if not match or label["score"] < min_score:
            continue
        lx,ly,rx,ry=bounds(label)
        h=max(1,ry-ly)
        for number in lines:
            digits=number["text"].strip()
            if number["score"]<min_score or not re.fullmatch(r"\d{3,12}",digits):
                continue
            a,b,c,d=bounds(number)
            overlap=max(0,min(rx,c)-max(lx,a))
            if 0<=b-ry<=1.5*h and overlap>=.45*min(rx-lx,c-a):
                found.append({
                    "lr_number":match.group(1)+digits,
                    "method":"split_prefix_geometry","role_hint":"lr",
                    "number_box":(min(lx,a),min(ly,b),max(rx,c),max(ry,d)),
                    "number_score":number["score"],"label_score":label["score"],
                    "prefix":match.group(1),"digits":digits,
                })
    values={item["lr_number"] for item in found}
    if len(values)>1:
        return {"lr_number":None,"method":"ambiguous_split_prefix"}
    return max(found,key=lambda item:item["number_score"]) if found else None

def candidate(lines, min_score):
    """Find an LR serial by its label and geometry, never by vendor name."""
    text = text_of(lines, 0.75)
    direct_values = fields.lr_values(text_of(lines, min_score))
    direct = fields.unique(direct_values)
    role = fields.classify(text)

    # Some transport forms use the abbreviated N.No. label. Accept that
    # abbreviation only with corroborating transport-form headings.
    transport_form = bool(
        re.search(r"\bF\.?\s*M\.?\s*NO\b", text, re.I)
        and re.search(r"\bDESCRIPTION\b", text, re.I)
    )
    if role in ("invoice", "confirmation_email", "receiving", "email_continuation"):
        return {"lr_number": None, "method": "not_lr_document"}
    if role == "lr":
        split = split_prefix_candidate(lines,min_score)
        if split:
            # A second handwritten numeric-only CN can corroborate the
            # suffix; a different full serial remains a genuine conflict.
            if split.get("lr_number") and all(v in (split["lr_number"],split["digits"]) for v in direct_values):
                return split
            return {"lr_number":None,"method":"ambiguous_layout"}
    if len(direct_values) > 1:
        return {"lr_number": None, "method": "ambiguous_layout"}

    found = []
    for label in lines:
        label_text = label["text"].strip()
        short_label = bool(re.fullmatch(r"(?:=\s*)?N\s*\.?\s*NO\.?\s*:?", label_text, re.I))
        docket_label = bool(re.fullmatch(r"(?:TRANSPORT\s+|LORRY\s+|BOOKING\s+)?DOCKET\s*(?:NO\.?|NUMBER|#)\s*:?", label_text, re.I))
        explicit_label = bool(re.fullmatch(fields.SERIAL_LABEL + r"\s*:?", label_text, re.I)) or (docket_label and role == "lr")
        title_label = bool(re.fullmatch(r"(?:CONSIGNMENT NOTE|GOODS RECEIPT|LORRY RECEIPT)", label_text, re.I))
        title_form = title_label and role == "lr" and bool(
            re.search(r"\bCONSIGNOR\b", text, re.I) and re.search(r"\bCONSIGNEE\b", text, re.I))
        if short_label and transport_form:
            label_min = 0.75 if label_text.startswith("=") else 0.80
        elif (explicit_label or title_form) and role == "lr":
            label_min = min_score
        else:
            continue
        if label["score"] < label_min:
            continue

        lx, ly, rx, ry = bounds(label)
        height = max(1, ry - ly)
        for number in lines:
            value = number["text"].strip()
            if number["score"] < min_score:
                continue
            pattern = r"\d{5,12}" if short_label or title_form else fields.IDENTIFIER
            if not re.fullmatch(pattern, value, re.I) or not any(c.isdigit() for c in value):
                continue
            x1, y1, x2, y2 = bounds(number)
            overlap = max(0, min(ry, y2) - max(ly, y1))
            to_right = (0 <= x1 - rx <= 5 * height
                        and overlap >= 0.55 * min(height, max(1, y2 - y1)))
            # Explicit labels can also have values immediately below.
            below = (not short_label and 0 <= y1 - ry <= height
                     and abs(x1 - lx) <= height / 2)
            # OCR boxes for adjacent handwritten/printed text may overlap.
            # Restrict such overlap to explicit serial labels and rightward centers.
            overlap_right = (explicit_label and not short_label
                and -0.85*height <= x1-rx < 0 and x2 > rx+height
                and (x1+x2)/2 > rx
                and overlap >= 0.55*min(height,max(1,y2-y1)))
            title_below = (title_form and 0 <= y1-ry <= 1.25*height
                and max(0,min(rx,x2)-max(lx,x1)) >= 0.75*min(rx-lx,x2-x1))
            if (title_below if title_form else to_right or below or overlap_right):
                found.append((value, number, label, short_label or title_form))

    if found and len({v[0] for v in found}) == 1 and (direct is None or direct == found[0][0]):
        value, number, label, short_label = max(found, key=lambda item: item[1]["score"])
        return {
            "lr_number": value, "method": "serial_label_geometry",
            "number_box": bounds(number), "number_score": number["score"],
            "label_score": label["score"], "role_hint": "lr",
            "short_label": short_label,
        }
    if found:
        return {"lr_number": None, "method": "ambiguous_layout",
                "role_hint": "lr" if role == "lr" or transport_form else None}
    return labelled_line_candidate(lines, direct, min_score)


def confirm_crop(lines, min_score, numeric_only=True):
    pattern = r"\d{5,10}" if numeric_only else fields.IDENTIFIER
    values = {
        line["text"].strip() for line in lines
        if line["score"] >= min_score
        and re.fullmatch(pattern, line["text"].strip(), re.I)
        and any(c.isdigit() for c in line["text"])
    }
    return next(iter(values)) if len(values) == 1 else None


def title_serial_region(lines, min_score):
    """Find the serial box directly under a single printed receipt title.

    This is only a crop proposal, not a serial read. Require a nearby printed
    No. label and party-form headings to avoid treating other numbers as LR.
    """
    text = text_of(lines, .70)
    if not (re.search(r"\bCONSIGNOR\b", text, re.I) and re.search(r"\bCONSIGNEE\b", text, re.I)):
        return None
    titles = [bounds(l) for l in lines if l["score"] >= min_score and
              re.fullmatch(r"(?:CONSIGNMENT NOTE|LORRY RECEIPT|GOODS RECEIPT)", l["text"].strip(), re.I)]
    if len(titles) != 1:
        return None
    x,y,a,b=titles[0]
    h=max(1,b-y)
    w=a-x
    left,right=x-.25*w,a+.15*w
    labels=[]
    for l in lines:
        if l["score"] < .65 or not re.match(r"^NO\s*[.:#]?\s*(?:[0-9? .-]*)$",l["text"].strip(),re.I):
            continue
        u,v,c,d=bounds(l)
        if b <= v <= b+3*h and left <= u <= x+.5*w and c <= right:
            labels.append((u,v,c,d))
    if len(labels)!=1:
        return None
    _,v,_,d=labels[0]
    return [int(left),int(max(b,v-.25*h)),int(right),int(min(b+4*h,d+1.25*h))]


def title_crop_serial(lines, min_score):
    """Require an unambiguous complete digit string in the proposed region."""
    values=set()
    for l in lines:
        if l["score"] < min_score:
            continue
        m=re.fullmatch(r"(?:NO\s*[.:#]?\s*)?(\d{5,12})",l["text"].strip(),re.I)
        if m:
            values.add(m.group(1))
        elif re.search(r"\d{3,}",l["text"]):
            # Multiple numbers, partial reads or punctuation are not evidence.
            return None
    return next(iter(values)) if len(values)==1 else None


def handwriting_region(lines, region):
    """Trim the serial retry to the label row, before the next labelled field."""
    x,y,a,b=region
    height=b-y
    labels=[bounds(l) for l in lines if l["score"]>=.65
            and re.fullmatch(r"NO\s*[.:#]?\s*[0-9? .-]*",l["text"].strip(),re.I)
            and y<=bounds(l)[1]<b and x<=bounds(l)[0]<a]
    if len(labels)!=1:
        return region
    lx,ly,rx,ry=labels[0]
    left=max(x,int(lx-.15*(ry-ly)))
    next_fields=[bounds(l)[1] for l in lines if l["score"]>=.80
                 and re.fullmatch(r"(?:DATE|LR DATE|CN DATE|DATED)\s*:?",l["text"].strip(),re.I)
                 and ry<=bounds(l)[1]<=b+.35*height and x<=bounds(l)[0]<a]
    bottom=min(b,min(next_fields)-1) if next_fields else b
    if bottom-y<.55*height or a-left<.55*(a-x):
        return region
    return [left,y,a,bottom]


def handwriting_variants(image):
    """Two local contrast treatments, preserving original source pixels separately."""
    import numpy as np
    from PIL import Image,ImageOps,ImageFilter
    rgb=image.convert("RGB")
    # Red channel provides high contrast for blue/green pen on yellow paper.
    red=rgb.getchannel("R")
    first=ImageOps.autocontrast(red,cutoff=1)
    # Background subtraction recovers faded carbon/pen strokes. A line must
    # run across most of the row before suppression; keep vertical intersections.
    gray=np.asarray(red).astype(np.int16)
    kernel=max(9,min(41, (image.height//4)|1))
    background=np.asarray(red.filter(ImageFilter.MaxFilter(kernel))).astype(np.int16)
    dark=np.clip((background-gray)*2,0,255).astype(np.uint8)
    mask=(dark>100).mean(axis=1)>.73
    indexes=np.flatnonzero(mask)
    for group in np.split(indexes,np.flatnonzero(np.diff(indexes)>1)+1):
        if not len(group) or len(group)>max(5,image.height*.07):
            continue
        top,bottom=int(group[0]),int(group[-1])+1
        if top>0 and bottom<dark.shape[0]:
            replacement=np.minimum(dark[top-1],dark[bottom])
            dark[top:bottom]=replacement
    second=ImageOps.autocontrast(Image.fromarray(255-dark),cutoff=1)
    def prepare(patch):
        # Avoid a vast OCR image; add white margin around the isolated serial.
        scale=min(3,max(1,170/patch.height))
        patch=patch.resize((round(patch.width*scale),round(patch.height*scale)),Image.Resampling.LANCZOS)
        return ImageOps.expand(patch.convert("RGB"),border=20,fill="white")
    return prepare(first),prepare(second)


def handwriting_serial(lines, min_score):
    value=title_crop_serial(lines,min_score)
    if not value:
        return None
    for line in lines:
        if line["score"] < .50:
            continue
        text=line["text"].strip()
        digits=re.findall(r"\d+",text)
        if digits and text != value and not re.fullmatch(r"NO\s*[.:#]?\s*"+re.escape(value),text,re.I):
            return None
    return value
