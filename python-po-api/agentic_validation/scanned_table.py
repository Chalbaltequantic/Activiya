"""Recover merged OCR rows using image-visible table rules, not expected values."""
import re
from decimal import Decimal
from statistics import median
import numpy as np
from PIL import Image, ImageOps
from . import native_rcm, spatial_extractor as spatial
from .lr_layout import bounds

HEADER_ALIASES = {
    key: {spatial.norm(a).replace(" ", "") for a in spatial.FIELDS[field]["aliases"]}
    for key, field in (("lr_number","lr_number"),("lr_date","lr_date"),
                       ("po_number","po_number"),("freight","freight_charge"))
}
# Ambiguous airway / e-waybill labels are not freight LR anchors.
HEADER_ALIASES["lr_number"] -= {spatial.norm(a).replace(" ", "")
    for a in spatial.FIELDS["lr_number"].get("mode_sensitive", [])}
HEADER_ALIASES["subtotal"] = {"subtotal", "subtot", "freighttotal", "totalfreight"}

def compact(text):
    return spatial.norm(text).replace(" ", "")


def merged_layout(lines, floor):
    """Require a single row spanning four independently located labelled columns."""
    strong = [l for l in lines if l["score"] >= floor]
    anchors = {}
    for key, aliases in HEADER_ALIASES.items():
        found = [l for l in strong if compact(l["text"]) in aliases]
        if key == "subtotal" and not found:
            # A wrapped header can share a box with the adjacent column.
            found = [l for l in strong if any(compact(l["text"]).endswith(s)
                     for s in aliases) and len(compact(l["text"])) <= 24]
        if len(found) != 1:
            return None
        anchors[key] = bounds(found[0])
    h = median(v[3]-v[1] for v in anchors.values())
    centers = {k:(v[0]+v[2])/2 for k,v in anchors.items()}
    # Subtotal must be at the right end of a freight charge table.
    # A merged last header is mapped to its rightward portion.
    a = anchors["subtotal"]
    centers["subtotal"] = a[2]-min((a[2]-a[0])*.35,h*.95)
    ycenters = [(v[1]+v[3])/2 for v in anchors.values()]
    if h < 6 or max(ycenters)-min(ycenters) > 1.6*h:
        return None
    if centers["subtotal"] <= centers["freight"]:
        return None
    required = [centers[k] for k in ("lr_number","lr_date","po_number","freight")]
    candidates = []
    end = max(v[3] for v in anchors.values())
    for line in strong:
        x,y,a,b = bounds(line)
        if (len(line["text"]) >= 25 and x <= min(required) and a >= max(required)
                and end-.35*h <= y <= end+2.2*h and h*.35 <= b-y <= 2.5*h):
            candidates.append(line)
    if len(candidates)!=1:
        return None
    row=candidates[0]
    summary=[]
    for line in strong:
        label,sep,_=line["text"].partition(":")
        label=spatial.norm(label)
        if not sep or label not in native_rcm.SUMMARY or label.startswith("net") or "payable" in label or "payble" in label:
            continue
        x,y,a,b=bounds(line)
        delta=(y+b)/2-row_center(row,(x+a)/2)
        if .45*h<=delta<=2.25*h:
            summary.append(line)
    if len(summary)!=1:
        return None
    return {"anchors":anchors,"centers":centers,"row":row,"height":h}


def bands(values, threshold):
    if not len(values):
        return []
    hit = np.flatnonzero(values >= threshold)
    if not len(hit):
        return []
    return [group.tolist() for group in np.split(hit,np.flatnonzero(np.diff(hit)>1)+1)]


def select_edges(gray, layout):
    """Detect long vertical rules across the header band; reject irregular grids."""
    h=layout["height"]
    anchors=layout["anchors"]
    row=layout["row"]
    x,y,a,b=bounds(row)
    left=max(0,int(min(x,min(v[0] for v in anchors.values()))-h))
    right=min(gray.shape[1],int(max(a,max(v[2] for v in anchors.values()))+h*.65))
    top=max(0,int(min(v[1] for v in anchors.values())-.55*h))
    bottom=min(gray.shape[0],int(y-.12*h))
    if bottom-top < h or right-left < 4*h:
        return []
    zone=gray[top:bottom,left:right]
    threshold=min(180,max(100,float(np.percentile(zone,90))-82))
    dark=zone<threshold
    mask=dark.copy()
    radius=max(1,min(5,int(h*.10)))
    for i in range(1,radius+1):
        mask[:,i:] |= dark[:,:-i]
        mask[:,:-i] |= dark[:,i:]
    coverage=mask.mean(axis=0)
    groups=bands(coverage,.75)
    edges=[left+int(round((g[0]+g[-1])/2)) for g in groups
           if len(g)<=max(12,h*.55)]
    if len(edges)<6 or len(edges)>32 or any(b-a<h*.70 for a,b in zip(edges,edges[1:])):
        return []
    return edges


def cell_index(edges, x):
    matches=[i for i in range(len(edges)-1) if edges[i]<x<edges[i+1]]
    return matches[0] if len(matches)==1 else None


def row_center(line,x):
    p=line["polygon"]
    # Interpolate center of top/bottom edges, including the modest
    # skew visible on photographed table rows.
    if len(p)!=4:
        return (bounds(line)[1]+bounds(line)[3])/2
    left=(p[0][1]+p[3][1])/2
    right=(p[1][1]+p[2][1])/2
    return left+(right-left)*(x-p[0][0])/max(1,p[1][0]-p[0][0])


def cell_box(gray, edges, index, layout):
    h=layout["height"]
    x,a=edges[index:index+2]
    margin=max(3,int(h*.085))
    x,a=x+margin,a-margin
    center=row_center(layout["row"],(x+a)/2)
    lo=max(0,int(center-1.45*h)); hi=min(gray.shape[0],int(center+1.45*h))
    if a<=x or hi<=lo:
        return None
    zone=gray[lo:hi,x:a]
    threshold=min(177,max(100,float(np.percentile(zone,90))-78))
    dark=zone<threshold
    cover=dark.mean(axis=1)
    groups=bands(cover,.60)
    edges_y=[(lo+g[0],lo+g[-1]) for g in groups if len(g)<=max(8,h*.35)]
    above=[y for y in edges_y if .25*h<=center-y[1]<=.95*h]
    below=[y for y in edges_y if .25*h<=y[0]-center<=.95*h]
    if not above or not below:
        return None
    y=min(above,key=lambda v:abs(center-v[1]-.45*h))[1]+1
    b=min(below,key=lambda v:abs(v[0]-center-.45*h))[0]
    if not .40*h<=b-y<=2.0*h:
        return None
    return [x,y,a,b]


def plan_crops(image, initial, retry, floor):
    one,two=merged_layout(initial,floor),merged_layout(retry,floor)
    if not one or not two:
        return None
    # Both full-page passes independently found the same column ordering.
    order=lambda v: sorted(v["centers"],key=v["centers"].get)
    if order(one)!=order(two):
        return None
    gray=np.asarray(ImageOps.grayscale(image))
    edges=select_edges(gray,two)
    if not edges:
        return None
    mapping={k:cell_index(edges,v) for k,v in two["centers"].items()}
    if None in mapping.values() or len(set(mapping.values()))!=len(mapping):
        return None
    if mapping["subtotal"]!=len(edges)-2:
        return None
    count=mapping["subtotal"]-mapping["freight"]
    if not 1<=count<=12:
        return None
    # Complete set of charge columns between base freight and subtotal.
    slots={k:mapping[k] for k in ("lr_number","lr_date","po_number","freight","subtotal")}
    for index in range(mapping["freight"]+1,mapping["subtotal"]):
        if index in slots.values():
            return None
        slots[f"charge_{index}"]=index
    boxes={k:cell_box(gray,edges,i,two) for k,i in slots.items()}
    if any(v is None for v in boxes.values()):
        return None
    return {"boxes":boxes,"header_boxes":two["anchors"],"vertical_rules":edges}


def crop_board(image, boxes, contrast=False):
    """Only source pixels, arranged with empty space so each cell is read alone."""
    cells=[]
    for key,box in boxes.items():
        crop=image.crop(tuple(box)).convert("RGB")
        if contrast:
            crop=ImageOps.autocontrast(ImageOps.grayscale(crop),cutoff=1).convert("RGB")
        scale=min(4,max(1,96/crop.height))
        crop=crop.resize((round(crop.width*scale),round(crop.height*scale)),Image.Resampling.LANCZOS)
        cells.append((key,crop))
    width=max(480,max(c.width for _,c in cells)+80)
    row_height=max(c.height for _,c in cells)+48
    board=Image.new("RGB",(width,row_height*len(cells)),"white")
    slots={}
    for i,(key,crop) in enumerate(cells):
        y=i*row_height+(row_height-crop.height)//2
        board.paste(crop,(40,y))
        slots[key]=[0,i*row_height,width,(i+1)*row_height]
    return board,slots


def read_board(lines, slots, floor):
    result={}
    for key,(x,y,a,b) in slots.items():
        values=[]
        for l in lines:
            if l["score"]<.50:
                continue
            u,v,c,d=bounds(l)
            if y<=v and d<=b and x<=u and c<=a and re.search(r"\d",l["text"]):
                values.append((l["text"].strip(),l["score"]))
        if len(values)!=1 or values[0][1]<floor:
            continue
        typ="identifier" if key in ("lr_number","po_number") else "date" if key=="lr_date" else "money"
        val=spatial.typed(values[0][0],typ)
        if val is not None:
            result[key]=val
    return result


def summary_value(line, lines, floor):
    text=line["text"].strip()
    if ":" not in text:
        return None
    val=spatial.typed(re.sub(r"\s+(?=\.\d+$)","",text.split(":",1)[1].strip()),"money")
    if val is not None:
        return val
    if text.split(":",1)[1].strip():
        return None
    a,b,c,d=bounds(line)
    h=max(1,d-b)
    neighbors=[]
    for other in lines:
        if other is line or other["score"]<floor:
            continue
        x,y,r,t=bounds(other)
        overlap=max(0,min(d,t)-max(b,y))
        if -.7*h<=x-c<=8*h and r>c and overlap>=.5*min(h,max(1,t-y)):
            money=spatial.typed(other["text"].strip(),"money")
            if money is not None:
                neighbors.append(money)
    return neighbors[0] if len(neighbors)==1 else None


def charge_summary(lines, floor):
    text="\n".join(l["text"] for l in lines if l["score"]>=floor)
    if not native_rcm.is_rcm(text):
        return None
    total=[]; net=[]; taxes={}
    for line in lines:
        if line["score"]<floor:
            continue
        raw=line["text"]
        if ":" not in raw:
            continue
        label=spatial.norm(raw.partition(":")[0])
        if label in native_rcm.SUMMARY:
            value=summary_value(line,lines,floor)
            if value is None:
                return None
            if label.startswith("net") or "payable" in label or "payble" in label:
                net.append(value)
            else:
                total.append(value)
        elif re.match(r"^(cgst|sgst|igst|utgst|cess)\b",label):
            value=summary_value(line,lines,floor)
            if value is None or Decimal(value)!=0:
                return None
            taxes[label.split()[0]]=value
    if len(set(total))!=1 or len(set(net))!=1 or total[0]!=net[0] or not {"cgst","sgst","igst"}<=set(taxes):
        return None
    return total[0]


def reconcile(first,second,keys,summary1,summary2):
    agreed={k:v for k,v in first.items() if k in second and v==second[k]}
    data={k:agreed[k] for k in ("lr_number","lr_date","po_number") if k in agreed}
    if "lr_number" not in data:
        data.pop("lr_date",None)
    amounts=[k for k in keys if k=="freight" or k.startswith("charge_")]
    if (summary1 and summary1==summary2 and agreed.get("subtotal")==summary1
            and all(k in agreed for k in amounts)
            and Decimal(agreed["freight"])>0
            and sum((Decimal(agreed[k]) for k in amounts),Decimal(0))==Decimal(summary1)):
        data["amount"]=summary1
        data["gross_amount"]=summary1
        data["amount_basis"]="rcm_scanned_ruled_row_reconciliation"
    return data
