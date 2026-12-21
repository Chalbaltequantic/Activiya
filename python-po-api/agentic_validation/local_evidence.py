"""Local image evidence for scanned freight documents; no network or new model."""
import math
import re
from datetime import datetime

import numpy as np
from PIL import Image, ImageOps

from .lr_layout import bounds
from .stamp_rank import ranked_regions

DATE = re.compile(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}")
REFERENCE = re.compile(r"\b(?:OUT(?:WARD)?|INWARD|RECEIVING\s+NO\.?|RECEIPT\s+NO\.?)\s*[:#-]?\s*([A-Z0-9][A-Z0-9/._-]{2,39})\s*$", re.I)
STAMP_LABEL = re.compile(r"\b(?:STAMP|SEAL)\b", re.I)
LABEL = re.compile(r"\b(?:SIGNATURE|SIGNATORY|STAMP\s*(?:&|AND)\s*SIG\w*)\b", re.I)


def date_candidates(lines, min_score):
    candidates = {}
    for line in lines:
        raw = line["text"].strip()
        if line["score"] < min_score or not DATE.fullmatch(raw):
            continue
        normalized = None
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y"):
            try:
                normalized = datetime.strptime(raw, fmt).date().isoformat()
                break
            except ValueError:
                continue
        if normalized:
            candidate = candidates.setdefault(normalized, {"date": normalized, "readings": []})
            candidate["readings"].append({"raw": raw, "score": line["score"], "box": list(bounds(line))})
    values = list(candidates.values())
    return {
        "date_candidate": values[0]["date"] if len(values) == 1 else None,
        "date_candidates": values,
        "date_candidate_status": "unlabelled_candidate" if len(values) == 1 else ("ambiguous" if values else "not_read"),
    }


def colored_ink_regions(image):
    # Group saturated, darker pixels into coarse spatial regions.
    # A colored region can also be a printed logo, handwritten text or artwork.
    width, height = image.size
    small = image.copy().convert("RGB")
    small.thumbnail((800, 800))
    rgb = np.asarray(small).astype(np.int16)
    low = rgb.min(axis=2)
    high = rgb.max(axis=2)
    mask = (high - low >= 35) & (low <= 180)
    density = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize((40, 40), Image.Resampling.BOX))
    occupied = density >= 10
    seen = set()
    regions = []
    for row in range(40):
        for col in range(40):
            if not occupied[row, col] or (row, col) in seen:
                continue
            todo = [(row, col)]
            seen.add((row, col))
            cells = []
            while todo:
                y, x = todo.pop()
                cells.append((y, x))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < 40 and 0 <= nx < 40 and occupied[ny, nx] and (ny, nx) not in seen:
                            seen.add((ny, nx))
                            todo.append((ny, nx))
            if len(cells) < 2 or len(cells) > 500:
                continue
            rows, cols = zip(*cells)
            x1, x2 = min(cols), max(cols) + 1
            y1, y2 = min(rows), max(rows) + 1
            box = [int(x1*width/40), int(y1*height/40), math.ceil(x2*width/40), math.ceil(y2*height/40)]
            if (box[2]-box[0]) * (box[3]-box[1]) > width*height*.35:
                continue
            regions.append({
                "box": box,
                "colored_cells": len(cells),
                "kind": "colored_ink_candidate",
            })
    return sorted(regions, key=lambda r: r["colored_cells"], reverse=True)[:6]


def residual_ink_regions(image, lines):
    """Locate compact unclassified dark marks after masking recognised text."""
    width, height = image.size
    small = image.copy().convert("L")
    small.thumbnail((800, 800))
    mask = np.array(small) < 135
    sx, sy = small.width / width, small.height / height
    for item in lines:
        x1,y1,x2,y2 = bounds(item)
        x1,y1 = max(0,int(x1*sx)-2), max(0,int(y1*sy)-2)
        x2,y2 = min(small.width,math.ceil(x2*sx)+2), min(small.height,math.ceil(y2*sy)+2)
        if x2 > x1 and y2 > y1:
            mask[y1:y2,x1:x2] = False
    mask[mask.mean(axis=1) > .65,:] = False
    mask[:,mask.mean(axis=0) > .65] = False
    # Reuse the coarse connected-region algorithm on the residual pixel mask.
    # Color is a temporary internal encoding, not evidence of actual color.
    encoded = np.full((*mask.shape,3), 255, dtype=np.uint8)
    encoded[mask] = (0, 0, 180)
    result = []
    for region in colored_ink_regions(Image.fromarray(encoded)):
        x1,y1,x2,y2 = region["box"]
        box = [int(x1/sx), int(y1/sy), min(width,math.ceil(x2/sx)), min(height,math.ceil(y2/sy))]
        w,h = box[2]-box[0],box[3]-box[1]
        if w >= width*.025 and h >= height*.025 and .2 <= w/max(1,h) <= 8:
            result.append({"box": box, "kind": "unclassified_dark_ink_candidate"})
    return result[:4]


def presence_summary(visual):
    status = visual.get("status")
    def outcome(key):
        count = len(visual.get(key, []))
        if count:
            return {"status": "candidate_detected", "candidate_count": count}
        return {"status": "not_checked" if status == "disabled" else
                "unavailable" if status == "unavailable" else "not_detected",
                "candidate_count": 0}
    return {
        "stamp": outcome("stamp_candidate_regions"),
        "handwritten_signature": outcome("signature_candidate_regions"),
        "unclassified_ink": outcome("unclassified_ink_regions"),
        "pdf_signed_field_present": any(w.get("signed") for w in visual["pdf_signature_widgets"]) if "pdf_signature_widgets" in visual else None,
        "authenticity": "not_verified",
        "note": "A candidate is not confirmed presence; not_detected does not prove absence.",
    }


def overlaps(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def signature_regions(image, lines, ink_regions):
    # A label by itself is not evidence of a signature.
    width, height = image.size
    result = []
    for line in lines:
        if line["score"] < .70 or not LABEL.search(line["text"]):
            continue
        x1, y1, x2, y2 = bounds(line)
        h = max(1, y2-y1)
        area = [max(0,x1-2*h), max(0,y1-4*h), min(width,x2+8*h), min(height,y2+4*h)]
        for region in ink_regions:
            if overlaps(area, region["box"]) and not overlaps([x1,y1,x2,y2], region["box"]):
                item = {"box": region["box"], "kind": "ink_near_signature_label", "label": line["text"]}
                if item not in result:
                    result.append(item)
        # For black ink, examine the neighboring region after masking recognized
        # text and long straight form rules. Remaining ink is still ambiguous.
        ax, ay, bx, by = area
        if bx <= ax or by <= ay:
            continue
        dark = np.asarray(image.crop(area).convert("L")) < 115
        for entry in lines:
            tx, ty, ux, uy = bounds(entry)
            tx, ty = max(ax,tx-2), max(ay,ty-2)
            ux, uy = min(bx,ux+2), min(by,uy+2)
            if ux > tx and uy > ty:
                dark[ty-ay:uy-ay,tx-ax:ux-ax] = False
        dark[dark.mean(axis=1) > .75, :] = False
        dark[:, dark.mean(axis=0) > .75] = False
        ys, xs = np.nonzero(dark)
        if len(xs) >= 80 and len(xs) / dark.size >= .003:
            ink_box = [ax+int(xs.min()), ay+int(ys.min()), ax+int(xs.max())+1, ay+int(ys.max())+1]
            if ink_box[2]-ink_box[0] >= 20 and ink_box[3]-ink_box[1] >= 6:
                result.append({"box": ink_box, "kind": "non_text_ink_near_signature_label", "label": line["text"]})
    # Wide ink shapes can be handwriting or signatures, not proof of either.
    for region in ink_regions:
        x1, y1, x2, y2 = region["box"]
        if y1 >= height*.45 and (x2-x1) >= 1.7*max(1,y2-y1):
            if not any(item["box"] == region["box"] for item in result):
                result.append({"box": region["box"], "kind": "wide_ink_candidate"})
    return result[:4]


def enhanced_crop(image, line):
    polygon = line.get("polygon", [])
    if len(polygon) >= 2:
        dx = polygon[1][0]-polygon[0][0]
        dy = polygon[1][1]-polygon[0][1]
        angle = math.degrees(math.atan2(dy, dx))
        if abs(angle) <= 35:
            image = image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    image.thumbnail((1200, 800))
    return ImageOps.autocontrast(ImageOps.grayscale(image)).convert("RGB")


def reference_readings(lines):
    readings = []
    for line in lines:
        text = line["text"].strip()
        match = REFERENCE.search(text)
        if not match or line["score"] < .55 or not any(ch.isdigit() for ch in match.group(1)):
            continue
        readings.append({"text": text, "reference": match.group(1), "score": line["score"],
                         "pass": "initial", "box": list(bounds(line))})
    return readings


def text_evidence(lines, min_score):
    """Always retain already-read OCR evidence, even without image analysis."""
    readings = reference_readings(lines)
    values = {r["reference"] for r in readings}
    return {
        **date_candidates(lines, min_score),
        "reference_readings": readings,
        "reference_candidate": None,
        "reference_candidate_status": "ambiguous" if len(values) > 1 else ("unconfirmed" if readings else "not_read"),
    }


def receiving_candidate_hint(evidence):
    # A weak outward/inward label plus repeated, spatially distinct date
    # evidence can suggest a receiving page, never confirm a POD.
    if not any(r["score"] >= .75 and r["pass"] == "initial" for r in evidence.get("reference_readings", [])):
        return False
    if evidence.get("date_candidate_status") != "unlabelled_candidate":
        return False
    readings = evidence.get("date_candidates", [])[0]["readings"]
    return any(not overlaps(a["box"], b["box"]) for i, a in enumerate(readings) for b in readings[i+1:])


def reference_evidence(lines, min_score, crop, run_ocr):
    readings = reference_readings(lines)
    targets = []
    for line in lines:
        match = REFERENCE.search(line["text"].strip())
        if not match or line["score"] < .55 or not any(ch.isdigit() for ch in match.group(1)):
            continue
        box = bounds(line)
        if box[2]-box[0] >= 20 and box[3]-box[1] >= 8:
            targets.append(line)
    retry_lines = []
    # At most one reference crop, chosen by OCR label evidence, never database values.
    if targets:
        line = max(targets, key=lambda l: l["score"])
        retry_lines = run_ocr(enhanced_crop(crop(bounds(line)), line), "receiving reference crop")
        for item in retry_lines:
            match = REFERENCE.search(item["text"].strip())
            if match and any(ch.isdigit() for ch in match.group(1)):
                readings.append({"text": item["text"], "reference": match.group(1), "score": item["score"], "pass": "crop"})
    initial = {r["reference"] for r in readings if r["pass"] == "initial" and r["score"] >= min_score}
    retry = {r["reference"] for r in readings if r["pass"] == "crop" and r["score"] >= min_score}
    values = {r["reference"] for r in readings}
    consensus = len(initial) == 1 and initial == retry and len(values) == 1
    return {
        "reference_readings": readings,
        "reference_crop_ocr_lines": retry_lines,
        "reference_candidate": next(iter(initial)) if consensus else None,
        "reference_candidate_status": "ocr_consensus" if consensus else ("ambiguous" if len(values) > 1 else ("unconfirmed" if readings else "not_read")),
    }


def inspect_scan(image, lines, min_score, crop, run_ocr, receiving=False, read_stamp_text=True):
    ink = colored_ink_regions(image)
    width, height = image.size
    # Prefer compact regions below the letterhead, excluding full-width banners.
    stamps = []
    for region in ink:
        x1, y1, x2, y2 = region["box"]
        shape = (x2-x1)/max(1,y2-y1)
        if y2 >= height*.22 and .45 <= shape <= 5 and (y2-y1) >= height*.035 and (x2-x1) >= width*.035:
            stamps.append(region)
    residual = residual_ink_regions(image, lines)
    # Unclassified dark ink near an actual stamp label is a candidate only.
    # A printed stamp instruction, without surrounding ink, is not evidence.
    for line in lines:
        if line["score"] < .70 or not STAMP_LABEL.search(line["text"]):
            continue
        x1,y1,x2,y2 = bounds(line)
        h = max(1,y2-y1)
        area = [max(0,x1-2*h),max(0,y1-3*h),min(width,x2+3*h),min(height,y2+8*h)]
        for region in residual:
            a,b,c,d = region["box"]
            ratio = (c-a)/max(1,d-b)
            if (overlaps(area, region["box"]) and not overlaps([x1,y1,x2,y2], region["box"])
                    and .45 <= ratio <= 3 and not any(overlaps(r["box"], region["box"]) for r in stamps)):
                stamps.append({"box":region["box"],"kind":"dark_ink_near_stamp_label"})
    stamps = ranked_regions(image,lines,stamps,colored_ink_regions)
    stamp_lines = []
    stamp_crop_status = "not_attempted"
    if stamps and not read_stamp_text:
        stamp_crop_status = "skipped_for_image_export"
    if stamps and read_stamp_text:
        # Only one additional OCR call per page for the most prominent candidate.
        region = stamps[0]
        try:
            patch = crop(region["box"])
            patch.thumbnail((1200, 800))
            stamp_lines = run_ocr(ImageOps.autocontrast(ImageOps.grayscale(patch)).convert("RGB"), "possible stamp crop")
            stamp_crop_status = "completed"
        except Exception:
            # Preserve the image region even if its text cannot be read.
            stamp_crop_status = "unavailable"
    result = {
        "status": "local_candidates",
        "authenticity": "not_verified",
        "coordinate_space": "initial_ocr_pixels",
        "image_size": [width,height],
        "colored_ink_regions": ink,
        "stamp_candidate_regions": stamps,
        "signature_candidate_regions": signature_regions(image, lines, ink),
        "unclassified_ink_regions": residual,
        "stamp_crop_ocr_status": stamp_crop_status,
        "stamp_crop_source_box": stamps[0]["box"] if stamps else None,
        "stamp_crop_ocr_lines": stamp_lines,
        "stamp_text": None,
        "stamp_text_candidates": [l for l in stamp_lines if l["score"] >= min_score],
        "stamp_visible": "not_confirmed",
        "signature_visible": "not_confirmed",
        "note": "Ink regions are review candidates only; no calibrated stamp or signature detector.",
    }
    if receiving:
        result.update(date_candidates(lines, min_score))
        try:
            result.update(reference_evidence(lines, min_score, crop, run_ocr))
            result["reference_crop_ocr_status"] = "completed"
        except Exception:
            result.update(text_evidence(lines, min_score))
            result["reference_crop_ocr_status"] = "unavailable"
    return result
