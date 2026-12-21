"""Conservative local stamp-candidate ranking. It does not authenticate ink."""
import math
import re

import numpy as np
from PIL import Image

from .lr_layout import bounds

COMPANY = re.compile(r"\b(?:LTD\.?|LIMITED|PVT\.?|LLP|PRIVATE|CORPORATION|COMPANY)\b",re.I)
ADDRESS = re.compile(r"\b(?:PLOT|ROAD|DISTT|DISTRICT|GSTIN|GST\s*NO|PIN\s*CODE|\d{6})\b",re.I)


def mask_for(rgb, hue):
    lo=rgb.min(2)
    hi=rgb.max(2)
    return (hi-lo>=35)&(lo<=180)&hue


def region_mask(image):
    rgb=np.asarray(image.convert("RGB")).astype(np.int16)
    hue=np.asarray(image.convert("HSV"))[:,:,0]
    # Distinct ink families avoid merging a purple stamp with blue
    # handwriting, green letterheads, or brown desk backgrounds.
    return {
        "purple":mask_for(rgb,(hue>=170)&(hue<225)),
        "blue":mask_for(rgb,(hue>=118)&(hue<175)),
        "red":mask_for(rgb,(hue>=225)|(hue<12)),
        "green":mask_for(rgb,(hue>=45)&(hue<118)),
    }


def ring_candidate(mask, box):
    """Find approximate circular outline in a compact colour region."""
    a,b,c,d=map(int,box)
    patch=Image.fromarray((mask[b:d,a:c].astype(np.uint8)*255))
    if min(patch.size)<15:
        return None
    factor=min(1,128/max(patch.size))
    patch=patch.resize((max(1,round(patch.width*factor)),max(1,round(patch.height*factor))),Image.Resampling.BOX)
    ink=np.asarray(patch)>35
    h,w=ink.shape
    angle=np.arange(48)*2*np.pi/48
    sin,cos=np.sin(angle),np.cos(angle)
    best=None
    # Search circles without requiring a clean enclosing border;
    # tolerate incomplete/overlapping seals.
    for radius in range(max(6,int(min(h,w)*.25)),int(min(h,w)*.56)+1,2):
        for cy in range(max(0,int(radius*.78)),min(h,int(h-radius*.78))+1,3):
            for cx in range(max(0,int(radius*.78)),min(w,int(w-radius*.78))+1,3):
                hits=np.zeros(len(angle),dtype=bool)
                for scale in (.88,.94,1.,1.06,1.12):
                    xx=np.rint(cx+scale*radius*cos).astype(int)
                    yy=np.rint(cy+scale*radius*sin).astype(int)
                    ok=(xx>=0)&(xx<w)&(yy>=0)&(yy<h)
                    hits[ok] |= ink[yy[ok],xx[ok]]
                coverage=float(hits.mean())
                if coverage<.70 or any(v.mean()<.50 for v in np.array_split(hits,4)):
                    continue
                # Reject filled rectangles / background blobs.
                yy,xx=np.ogrid[:h,:w]
                inside=(xx-cx)**2+(yy-cy)**2 <= (radius*.65)**2
                if inside.any() and ink[inside].mean()>.52:
                    continue
                rank=coverage+min(radius/min(h,w),.5)*.15
                if best is None or rank>best[0]:
                    best=(rank,cx,cy,radius,coverage)
    if best:
        _,cx,cy,radius,coverage=best
        # Ensure the original mark and outer rim are preserved.
        r=radius*1.16/factor
        center_x=a+cx/factor;center_y=b+cy/factor
        return {"box":[max(0,math.floor(center_x-r)),max(0,math.floor(center_y-r)),
                       min(mask.shape[1],math.ceil(center_x+r)),min(mask.shape[0],math.ceil(center_y+r))],
                "kind":"circular_ink_candidate","outline_coverage":round(coverage,3),
                "rank":3}
    return None


def ranked_regions(image, lines, regions, colored_regions):
    width,height=image.size
    masks=region_mask(image)
    marks=[]
    for name,mask in masks.items():
        # Reuse connected-region algorithm on an isolated hue mask.
        # Use the original resolution only for evidence rendering.
        enc=np.full((height,width,3),255,np.uint8)
        enc[mask]=(0,0,180)
        for region in colored_regions(Image.fromarray(enc)):
            a,b,c,d=region["box"]
            if b<height*.22 or (c-a)<width*.04 or (d-b)<height*.04:
                continue
            if (c-a)>(d-b)*2.2 or (d-b)>(c-a)*2.2:
                continue
            circle=ring_candidate(mask,region["box"])
            if circle:
                circle["ink_family"]=name
                marks.append(circle)
    # A lower-page, coloured company-name line with nearby address/GST
    # text is a borderless stamp candidate, not just any blue handwriting.
    for line in lines:
        if line["score"]<.85 or not COMPANY.search(line["text"]):
            continue
        a,b,c,d=bounds(line)
        if b<height*.46 or re.match(r"\s*(?:FOR|DIGITALLY SIGNED BY)\b",line["text"],re.I):
            continue
        if c<=a or d<=b:
            continue
        a,b,c,d=map(int,(a,b,c,d))
        slices={key:mask[max(0,b):min(height,d),max(0,a):min(width,c)] for key,mask in masks.items()}
        color_counts={key:float(pix.mean()) if pix.size else 0.0 for key,pix in slices.items()}
        hue=max(color_counts,key=color_counts.get)
        if color_counts[hue]<.025:
            continue
        h=max(1,d-b)
        associated=[]
        for other in lines:
            x,y,z,t=map(int,bounds(other))
            if other["score"]<.65 or not ADDRESS.search(other["text"]):
                continue
            if 0<=y-b<=4*h and max(a,x)<min(c,z):
                pix=masks[hue][max(0,y):min(height,t),max(0,x):min(width,z)]
                if pix.size and pix.mean()>.015:
                    associated.append((x,y,z,t))
        if associated:
            marks.append({"box":[min([a]+[v[0] for v in associated]),b,max([c]+[v[2] for v in associated]),max([d]+[v[3] for v in associated])],
                          "kind":"colored_company_address_candidate","ink_family":hue,"rank":3})
    def iou(a,b):
        overlap=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
        return overlap/max(1,(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-overlap)
    selected=[]
    for region in sorted(marks,key=lambda r:(r["rank"],r.get("outline_coverage",0)),reverse=True):
        if not any(iou(region["box"],old["box"])>.35 for old in selected):
            selected.append(region)
    if selected:
        return selected[:4]
    # No shape/text-supported candidate: retain conservative review
    # candidates, excluding edge/background and large filled blobs.
    for region in regions:
        a,b,c,d=region["box"]
        if d>=height*.985 and b>=height*.90:
            continue
        crop=np.asarray(image.crop((a,b,c,d)).convert("RGB")).astype(np.int16)
        if crop.size==0:
            continue
        colored=(crop.max(2)-crop.min(2)>=35)&(crop.min(2)<=180)
        if colored.mean()>.58:
            continue
        selected.append({**region,"rank":1,"kind":region["kind"],"ranking_status":"weak_unclassified"})
    return selected[:2]
