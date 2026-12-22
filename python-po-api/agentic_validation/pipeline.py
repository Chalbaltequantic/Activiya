"""Content-based, variable-page extraction pipeline, independent from the existing freight_reader."""
from time import monotonic
import logging

import pymupdf
from PIL import Image, ImageOps

from . import tax_reconciliation
from .gstin_roles import resolve_linked_roles
from . import config, fields, spatial_extractor as spatial, freight_detail, native_rcm, orientation, scanned_table
from .local_evidence import inspect_scan, REFERENCE, DATE, text_evidence, receiving_candidate_hint, presence_summary
from .layout import extract_layout
from .lr_layout import candidate, confirm_crop, split_prefix_candidate, title_serial_region, title_crop_serial, handwriting_region, handwriting_variants, handwriting_serial, abbreviated_serial_region, abbreviated_crop_serial
from .scan_invoice import scan_invoice_fields
from .ocr_engine import recognize, text_of
from .signature_checker import inspect_pdf_signature, merge_visible_ocr
from .receiving import read_receiving
from .evidence_export import native_lines, signature_widgets, safe_box

log = logging.getLogger("uvicorn.error")

class DocumentError(ValueError):
    pass


def render(page, max_side=1600):
    # Cap the image to avoid exhausting memory on oversized PDF pages.
    scale = min(300 / 72, max_side / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def timed_ocr(image, page_number, phase):
    started = monotonic()
    log.info("Page %s %s OCR started (%sx%s)", page_number, phase, image.width, image.height)
    lines = recognize(image)
    log.info("Page %s %s OCR finished in %.2fs (%s lines)", page_number, phase, monotonic()-started, len(lines))
    return lines


def crop_number(page, image, box):
    # Map the detected rectangle back to a small high-resolution PDF clip.
    x1, y1, x2, y2 = box
    margin = max(4, int((y2-y1)*0.15))
    sx = page.rect.width / image.width
    sy = page.rect.height / image.height
    clip = pymupdf.Rect(
        page.rect.x0 + max(0,x1-margin)*sx, page.rect.y0 + max(0,y1-margin)*sy,
        page.rect.x0 + min(image.width,x2+margin)*sx,
        page.rect.y0 + min(image.height,y2+margin)*sy)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(4,4), clip=clip, alpha=False)
    return Image.frombytes("RGB", (pix.width,pix.height),pix.samples)


def same_fields(first, second, names):
    return {name: first.get(name) if first.get(name) and first.get(name) == second.get(name) else None
            for name in names}


def classify_scan(lines):
    """Detect the page type, including known LR geometry, without database values."""
    text = text_of(lines, config.MIN_SCORE)
    role = fields.classify(text)
    if role == "unknown" and fields.classify(text_of(lines, 0.75)) == "lr":
        role = "lr"

    if config.SPATIAL_ENABLED:
        role = spatial.classify_aliases(text, role)
    lr_candidate = candidate(lines, config.MIN_SCORE)
    if config.SPATIAL_ENABLED:
        lr_candidate = spatial.lr_alias_candidate(lines, config.MIN_SCORE, lr_candidate, role)
    if role == "unknown" and lr_candidate.get("role_hint") == "lr":
        role = "lr"

    if config.SPATIAL_ENABLED and role in ("lr", "unknown") and spatial.is_lr_reverse(text, lr_candidate):
        role = "lr_reverse"
    return role, lr_candidate


def invoice_data(page, native, strong_text, use_native, detail, warnings):
    number = detail["page"]
    if use_native:
        data = fields.invoice_fields(native)
        detail["conflicting_fields"] = list(data.get("conflicting_fields", []))
        for key in detail["conflicting_fields"]:
            data[key] = None
            warnings.append(f"Page {number}: conflicting labelled invoice {key}")
        if data.get("invoice_continuation"):
            if len(data.get("invoice_cn_candidates", [])) != 1:
                warnings.append(f"Page {number}: invoice continuation CN row is missing or ambiguous")
                detail.setdefault("conflicting_fields", []).append("lr_number")
            detail["field_source"] = "native invoice continuation table"
            return data
        layout = extract_layout(page)
        detail["conflicting_fields"].extend(layout.pop("conflicting_fields", []))
        for key in detail["conflicting_fields"]:
            data[key] = None
        for key, value in layout.items():
            if key in detail["conflicting_fields"]:
                continue
            if key in ("amount", "po_number", "lr_number", "lr_date", "gross_amount") and data.get(key) and data[key] != value:
                warnings.append(f"Page {number}: ambiguous invoice {key}; native and layout candidates differ")
                data[key] = None
                detail.setdefault("conflicting_fields", []).append(key)
            else:
                data[key] = value
        data["conflicting_fields"] = sorted(set(detail["conflicting_fields"]))
        if not data.get("lr_number"):
            data["lr_date"] = None
        if not data.get("amount"):
            data["amount_basis"] = None
        detail["field_source"] = "native text and geometric layout"
        if config.SPATIAL_ENABLED:
            data = spatial.enrich(data, detail, spatial.parse_native(page), warnings)
            data = native_rcm.enrich(page, native, data, detail, warnings)
        return data

    image = ImageOps.autocontrast(ImageOps.grayscale(orientation.rotate(render(page, 2400), detail.get("ocr_rotation_degrees", 0)))).convert("RGB")
    retry = timed_ocr(image, number, "invoice contrast")
    first = scan_invoice_fields(detail["ocr_lines"], config.MIN_SCORE)
    second = scan_invoice_fields(retry, config.MIN_SCORE)
    names = ("invoice_number", "po_number", "lr_number", "amount", "gross_amount", "invoice_date", "amount_basis", "lr_date", "vendor_gstin", "customer_gstin", "vendor_gstin_candidate", "customer_gstin_candidate")
    data = same_fields(first, second, names)
    data["gstins_found"] = sorted(set(first["gstins_found"]) & set(second["gstins_found"]))
    data["gstin_role_status"] = ("explicit_labels" if data.get("vendor_gstin") and data.get("customer_gstin")
        else "partial_or_candidates" if data.get("vendor_gstin_candidate") or data.get("customer_gstin_candidate") else "unassigned")
    detail["field_source"] = "OCR original and contrast consensus"
    detail["field_candidates"] = [first, second]
    detail["retry_ocr_lines"] = retry
    detail["conflicting_fields"] = sorted(set(
        first.get("conflicting_fields", []) + second.get("conflicting_fields", []) + [
            name for name in names if first.get(name) and second.get(name) and first[name] != second[name]
        ]
    ))
    for key in detail["conflicting_fields"]:
        data[key] = None
    if detail["conflicting_fields"]:
        warnings.append(f"Page {number}: invoice OCR passes disagree on {', '.join(detail['conflicting_fields'])}")
    if config.SPATIAL_ENABLED:
        reads = spatial.consensus(
            spatial.parse_ocr(detail["ocr_lines"], config.MIN_SCORE),
            spatial.parse_ocr(retry, config.MIN_SCORE))
        data = spatial.enrich(data, detail, reads, warnings)
        missing=any(not data.get(k) for k in ("lr_number","po_number","amount"))
        if missing and not set(detail.get("conflicting_fields",[])) & {"lr_number","po_number","lr_date","amount","gross_amount"}:
            if (scanned_table.merged_layout(detail["ocr_lines"],config.MIN_SCORE)
                    and scanned_table.merged_layout(retry,config.MIN_SCORE)):
                original=orientation.rotate(render(page,2400),detail.get("ocr_rotation_degrees",0))
                plan=scanned_table.plan_crops(original,detail["ocr_lines"],retry,config.MIN_SCORE)
                if plan:
                    from .scanned_table import crop_board, read_board, charge_summary, reconcile
                    board,slots=crop_board(original,plan["boxes"])
                    one=timed_ocr(board,number,"separated table cells")
                    board,slots2=crop_board(original,plan["boxes"],True)
                    two=timed_ocr(board,number,"separated table cells contrast")
                    a,b=read_board(one,slots,config.MIN_SCORE),read_board(two,slots2,config.MIN_SCORE)
                    recovered=reconcile(a,b,plan["boxes"],charge_summary(detail["ocr_lines"],config.MIN_SCORE),charge_summary(retry,config.MIN_SCORE))
                    conflicts={k for k,v in recovered.items() if k!="amount_basis" and data.get(k) and data[k]!=v}
                    detail["scanned_table_recovery"]={**plan,"cells_first":a,"cells_second":b,
                        "first_ocr_lines":one,"second_ocr_lines":two,"recovered":recovered,"conflicts":sorted(conflicts)}
                    if conflicts:
                        warnings.append(f"Page {number}: ruled cell recovery disagrees; no fields replaced")
                        for k in conflicts:
                            data[k]=None
                        detail["conflicting_fields"]=data["conflicting_fields"]=sorted(set(data.get("conflicting_fields",[]))|conflicts)
                    else:
                        for k,v in recovered.items():
                            if not data.get(k):
                                data[k]=v
                                if k=="amount":
                                    data["amount_basis"]=recovered["amount_basis"]
                        if recovered.get("amount") and not data.get("amount_basis"):
                            data["amount_basis"]=recovered["amount_basis"]
    if not data.get("amount"):
        data["amount_basis"]=None
    if not data.get("lr_number"):
        data["lr_date"]=None
    return data


def corroborate_lr(first, second, original, retry):
    if bool(first.get("lr_number")) == bool(second.get("lr_number")):
        return first, second
    strong, weak, lines = (first, second, retry) if first.get("lr_number") else (second, first, original)
    if weak.get("method", "").startswith("ambiguous") or weak.get("method") == "not_lr_document":
        return first, second
    candidate_read = spatial.lr_alias_candidate(lines, min(config.MIN_SCORE, .75),
        candidate(lines, min(config.MIN_SCORE, .75)), "lr")
    if candidate_read.get("lr_number") != strong.get("lr_number"):
        return first, second
    if candidate_read.get("method") not in ("labelled_line_geometry", "serial_label_geometry",
            "split_prefix_geometry", "spatial_alias", "abbreviated_serial_geometry"):
        return first, second
    candidate_read["corroborating_score_floor"] = min(config.MIN_SCORE, .75)
    return (first, candidate_read) if first.get("lr_number") else (candidate_read, second)


def alias_retry_region(reading):
    """Only crop an independently decoded label/value pair; no fixed template."""
    if reading.get("method") != "spatial_alias" or not reading.get("lr_number"):
        return None
    boxes = []
    for evidence in reading.get("alias_evidence", []):
        if evidence.get("value") != reading["lr_number"]:
            continue
        label, value = evidence.get("label_box"), evidence.get("value_box")
        if not label or not value or len(label) != 4 or len(value) != 4:
            continue
        if evidence.get("method") not in ("right_of_label", "below_label", "inline"):
            continue
        if label[2] <= label[0] or label[3] <= label[1] or value[2] <= value[0] or value[3] <= value[1]:
            continue
        boxes.append([min(label[0], value[0]), min(label[1], value[1]),
                      max(label[2], value[2]), max(label[3], value[3])])
    return boxes[0] if len(boxes) == 1 else None


def recover_alias_crop(page, image, first, second, original, retry, detail):
    """Bounded third reading, only when one pass has a serial and the other does not."""
    if bool(first.get("lr_number")) == bool(second.get("lr_number")):
        return first, second
    strong, weak, weak_lines, side = (first, second, retry, 0) if first.get("lr_number") else (second, first, original, 1)
    if weak.get("method", "").startswith("ambiguous") or weak.get("method") == "not_lr_document":
        return first, second
    floor = min(config.MIN_SCORE, .75)
    moderate = spatial.lr_alias_candidate(weak_lines, floor, candidate(weak_lines, floor), "lr")
    if moderate.get("method", "").startswith("ambiguous") or moderate.get("lr_number") not in (None, strong["lr_number"]):
        return first, second
    region = alias_retry_region(strong)
    isolated_number = strong.get("method") == "serial_label_geometry" and strong.get("number_box")
    if isolated_number:
        region = strong["number_box"]
    abbreviated = strong.get("method") == "abbreviated_serial_geometry"
    if abbreviated:
        region = strong.get("number_box")
    if region is None:
        return first, second
    high = orientation.rotate(render(page, 2400), detail.get("ocr_rotation_degrees", 0))
    source = image if side == 0 else high
    sx, sy = high.width/source.width, high.height/source.height
    box = safe_box([region[0]*sx,region[1]*sy,region[2]*sx,region[3]*sy], high, 12)
    if not box or (box[2]-box[0])*(box[3]-box[1]) > high.width*high.height*.12:
        return first, second
    patch = high.crop(box)
    # Preserve original color and geometry rather than making another full page pass.
    patch.thumbnail((1200, 600))
    lines = timed_ocr(patch, detail["page"], "labelled LR alias crop")
    if abbreviated:
        read = {"lr_number": abbreviated_crop_serial(lines, config.MIN_SCORE, strong["abbreviation"]),
                "method": "abbreviated_serial_crop"}
    elif isolated_number:
        read = {"lr_number": confirm_crop(lines, config.MIN_SCORE, numeric_only=strong.get("short_label", False)),
                "method": "isolated_labelled_serial"}
    else:
        read = spatial.lr_alias_candidate(lines, config.MIN_SCORE, candidate(lines, config.MIN_SCORE), "lr")
    detail["alias_crop_retry"] = {"box": box, "ocr_lines": lines, "candidate": read}
    if read.get("lr_number") != strong["lr_number"]:
        return first, second
    read["method"] = "labelled_alias_crop"
    return (first, read) if side == 0 else (read, second)


def lr_data(page, image, first, detail, warnings):
    number = detail["page"]
    crop_box = first.get("number_box")
    if crop_box and first["method"] in ("serial_label_geometry", "labelled_line_geometry", "split_prefix_geometry"):
        if detail.get("ocr_rotation_degrees") or page.rotation:
            high = orientation.rotate(render(page, 2400), detail.get("ocr_rotation_degrees", 0))
            sx, sy = high.width/image.width, high.height/image.height
            box = [crop_box[0]*sx, crop_box[1]*sy, crop_box[2]*sx, crop_box[3]*sy]
            patch = high.crop(safe_box(box, high, 12))
        else:
            patch = crop_number(page, image, crop_box)
        patch = ImageOps.autocontrast(ImageOps.grayscale(patch)).convert("RGB")
        retry = timed_ocr(patch, number, "serial crop")
        if first["method"] == "serial_label_geometry":
            value = confirm_crop(retry, config.MIN_SCORE, numeric_only=first.get("short_label", False))
        elif first["method"] == "split_prefix_geometry":
            value = (split_prefix_candidate(retry,config.MIN_SCORE) or {}).get("lr_number")
        else:
            value = fields.lr_fields(text_of(retry, config.MIN_SCORE))["lr_number"]
            # The whole original label is in the crop. Do not accept an
            # unrelated standalone number if no label can be read again.
        second = {"lr_number": value, "method": "serial_crop"}
        retry_method = "targeted_serial_crop"
        detail["retry_coordinate_space"] = "crop"
        if value is None:
            # Keep the original crop evidence; fall back to the existing
            # two-pass full-page OCR if the labelled crop is unreadable.
            detail["serial_crop_ocr_lines"] = retry
            patch = ImageOps.autocontrast(ImageOps.grayscale(orientation.rotate(render(page, 2400), detail.get("ocr_rotation_degrees", 0)))).convert("RGB")
            retry = timed_ocr(patch, number, "LR contrast")
            second = candidate(retry, config.MIN_SCORE)
            retry_method = "full_page_contrast_after_crop"
            detail["retry_coordinate_space"] = "full_page_2400"
    else:
        patch = ImageOps.autocontrast(ImageOps.grayscale(orientation.rotate(render(page, 2400), detail.get("ocr_rotation_degrees", 0)))).convert("RGB")
        retry = timed_ocr(patch, number, "LR contrast")
        second = candidate(retry, config.MIN_SCORE)
        retry_method = "full_page_contrast"
        detail["retry_coordinate_space"] = "full_page_2400"

    if config.SPATIAL_ENABLED and retry_method in ("full_page_contrast", "full_page_contrast_after_crop"):
        second = spatial.lr_alias_candidate(retry, config.MIN_SCORE, second, "lr")
    # A moderate-confidence labelled reading may corroborate an independent
    # high-confidence pass, but cannot override disagreement or stand alone.
    if config.SPATIAL_ENABLED and retry_method.startswith("full_page"):
        original = detail["ocr_lines"]
        first, second = corroborate_lr(first, second, original, retry)
        first, second = recover_alias_crop(page, image, first, second, original, retry, detail)
        if any(read.get("method") == "labelled_alias_crop" for read in (first, second)):
            retry_method = "labelled_alias_crop_consensus"
    # Faint bare CN/LR/GR labels: two fresh readings of the actual header row.
    # This is independent of invoice and database values.
    if (config.SPATIAL_ENABLED and retry_method.startswith("full_page")
            and not first.get("lr_number") and not second.get("lr_number")
            and not any(read.get("method","").startswith("ambiguous") or read.get("method") == "not_lr_document"
                        for read in (first,second))):
        proposal = abbreviated_serial_region(detail["ocr_lines"],config.MIN_SCORE)
        from_contrast = False
        if not proposal:
            proposal = abbreviated_serial_region(retry,config.MIN_SCORE)
            from_contrast = True
        if proposal:
            high = orientation.rotate(render(page,2400),detail.get("ocr_rotation_degrees",0))
            sx,sy = (1,1) if from_contrast else (high.width/image.width,high.height/image.height)
            x,y,a,b = proposal["box"]
            box = safe_box([x*sx,y*sy,a*sx,b*sy],high)
            if box and (box[2]-box[0])*(box[3]-box[1]) <= high.width*high.height*.12:
                focus = high.crop(box)
                one,two = handwriting_variants(focus)
                raw = [timed_ocr(patch,number,phase) for patch,phase in
                       ((one,"abbreviated LR enhanced"),(two,"abbreviated LR background"))]
                values = [abbreviated_crop_serial(lines,config.MIN_SCORE,proposal["abbreviation"]) for lines in raw]
                moderate = [candidate(lines,min(config.MIN_SCORE,.75)) for lines in (detail["ocr_lines"],retry)]
                agreed = bool(values[0] and values[0] == values[1]
                    and all(not read.get("method","").startswith("ambiguous")
                            and read.get("lr_number") in (None,values[0]) for read in moderate))
                detail["abbreviated_serial_retry"] = {"box":box,"abbreviation":proposal["abbreviation"],
                    "ocr_lines":raw,"readings":values,"confirmed":agreed,
                    "anchor_pass":"contrast" if from_contrast else "original"}
                if agreed:
                    first = {"lr_number":values[0],"method":"abbreviated_header_ink"}
                    second = {"lr_number":values[1],"method":"abbreviated_header_background"}
                    retry_method = "abbreviated_header_two_pass"
    # If both full-page passes failed, try the labelled serial box itself,
    # never an expected number or a fixed vendor coordinate.
    if (config.SPATIAL_ENABLED and retry_method.startswith("full_page")
            and not first.get("lr_number") and not second.get("lr_number")
            and not first.get("method", "").startswith("ambiguous")
            and not second.get("method", "").startswith("ambiguous")):
        region = title_serial_region(detail["ocr_lines"], config.MIN_SCORE)
        if region:
            high = orientation.rotate(render(page, 2400), detail.get("ocr_rotation_degrees", 0))
            sx, sy = high.width/image.width, high.height/image.height
            box = safe_box([region[0]*sx, region[1]*sy, region[2]*sx, region[3]*sy],high)
            if box:
                focus = high.crop(box)
                focus = focus.resize((focus.width*2,focus.height*2), Image.Resampling.LANCZOS)
                one = timed_ocr(focus, number, "labelled serial region")
                two = timed_ocr(ImageOps.autocontrast(ImageOps.grayscale(focus)).convert("RGB"),
                                number, "labelled serial region contrast")
                a,b = title_crop_serial(one,config.MIN_SCORE),title_crop_serial(two,config.MIN_SCORE)
                detail["serial_region_ocr"] = {"box":region,"original":one,"contrast":two}
                if a and a==b:
                    first={"lr_number":a,"method":"labelled_serial_region"}
                    second={"lr_number":b,"method":"labelled_serial_region_contrast"}
                    retry_method="targeted_title_region_two_pass"
                elif not a and not b:
                    # Only when the ordinary cropped readings both failed.
                    # Do not attempt to override contradictory digits.
                    refined=handwriting_region(detail["ocr_lines"],region)
                    new_box=safe_box([refined[0]*sx,refined[1]*sy,refined[2]*sx,refined[3]*sy],high)
                    if new_box:
                        enhanced=handwriting_variants(high.crop(new_box))
                        reads=[timed_ocr(patch,number,phase) for patch,phase in zip(enhanced,
                            ("faint serial ink","faint serial background"))]
                        values=[handwriting_serial(read,config.MIN_SCORE) for read in reads]
                        detail["handwriting_retry"]={"box":refined,"ocr_lines":reads,"confirmed":bool(values[0] and values[0]==values[1])}
                        if values[0] and values[0]==values[1]:
                            first={"lr_number":values[0],"method":"faint_ink_serial"}
                            second={"lr_number":values[1],"method":"faint_background_serial"}
                            retry_method="targeted_handwriting_two_pass"
    data = same_fields(first, second, ("lr_number",))
    data["serial_number_evidence"] = {
        "method": "paddle_two_pass", "retry_method": retry_method, "source_page": number,
        "raw_serial_number": data["lr_number"], "serial_number": data["lr_number"],
        "candidates": [first, second], "status": "ocr_consensus" if data["lr_number"] else "ambiguous",
    }
    detail["field_source"] = "OCR original and contrast consensus"
    detail["retry_ocr_lines"] = retry
    data["delivery_exception_candidates"] = delivery_exception_candidates(detail.get("ocr_lines",[]))
    if data["delivery_exception_candidates"]:
        warnings.append(f"Page {number}: possible delivery discrepancy in LR remarks; manual review required")
    if not data["lr_number"]:
        warnings.append(f"Page {number}: LR number could not be independently read with agreement")
    return data


def delivery_exception_candidates(lines):
    import re
    pattern = re.compile(r"\d+\s*(?:BOX(?:ES)?|PKGS?|CARTONS?|ITEMS?)\s*(?:EXCESS|SHORT(?:AGE)?|DAMAGED?|MISSING)\b|\b(?:PRODUCT\s+INTERCHANGE|UNLOADING\s+CHARGES?)\b",re.I)
    return [{"text":line["text"],"score":line["score"],"status":"review_candidate"}
            for line in lines if line["score"]>=.70 and pattern.search(line["text"])]


def receiving_data(text, visual, role):
    data = read_receiving(text, visual)
    data.update({
        "document_type_candidate": visual.get("document_type"),
        "type_confirmed_by_ocr": role == "receiving",
        "visual_date_candidate": visual.get("receiving_date"),
        "visual_receiver_candidate": visual.get("receiver_name"),
        "visual_reference_candidate": visual.get("receiving_reference"),
        "receiving_date_candidate": visual.get("date_candidate"),
        "receiving_date_candidate_status": visual.get("date_candidate_status", "not_read"),
        "receiving_date_readings": visual.get("date_candidates", []),
        "reference_candidate": visual.get("reference_candidate"),
        "reference_candidate_status": visual.get("reference_candidate_status", "not_read"),
        "reference_readings": visual.get("reference_readings", []),
        "stamp_text_candidates": visual.get("stamp_text_candidates", []),
        "stamp_candidate_regions": visual.get("stamp_candidate_regions", []),
        "signature_candidate_regions": visual.get("signature_candidate_regions", []),
    })
    return data


def merge_invoices(records, warnings):
    """Only combine pages sharing one explicit invoice number; never mix invoices."""
    if not records:
        warnings.append("Invoice page not found or unreadable")
        return {}, []

    numbers = {record["data"].get("invoice_number") for record in records}
    if len(records) > 1 and (None in numbers or len(numbers) != 1):
        warnings.append("Multiple invoice pages found without one matching invoice number; invoice selection ambiguous")
        return {}, []

    # A single invoice can retain the legacy keys and parse candidates.
    result = dict(records[0]["data"])
    if all(r["data"].get("invoice_continuation") for r in records):
        warnings.append("Invoice cover page not found; only invoice continuation pages detected")
    merge_conflicts = set()
    if len(records) > 1:
        for name in ("invoice_number", "invoice_date", "po_number", "lr_number", "lr_date", "amount",
                     "gross_amount", "vendor_gstin", "customer_gstin", "vendor_gstin_candidate", "customer_gstin_candidate"):
            values = {r["data"].get(name) for r in records if r["data"].get(name)}
            conflict = any(name in r["detail"].get("conflicting_fields", []) for r in records)
            if len(values) > 1 or conflict:
                merge_conflicts.add(name)
                result[name] = None
                warnings.append(f"Conflicting invoice {name} across pages; manual review required")
            else:
                result[name] = next(iter(values)) if values else None
        result["gstins_found"] = sorted({g for r in records for g in r["data"].get("gstins_found", [])})
        bases = {r["data"].get("amount_basis") for r in records if r["data"].get("amount_basis")}
        result["amount_basis"] = next(iter(bases)) if result.get("amount") and len(bases) == 1 else None

    if not result.get("lr_number"):
        result["lr_date"] = None
    for field in ("vendor_gstin", "customer_gstin"):
        if field in merge_conflicts or any(field in r["detail"].get("conflicting_fields", []) for r in records):
            merge_conflicts.add(field)
            result[field] = result[field + "_candidate"] = None
    if len(records) > 1:
        result["conflicting_fields"] = sorted(merge_conflicts | {f for r in records for f in r["detail"].get("conflicting_fields", [])})
        result["gstin_role_status"] = ("explicit_labels" if result.get("vendor_gstin") and result.get("customer_gstin")
            else "partial_or_candidates" if result.get("vendor_gstin_candidate") or result.get("customer_gstin_candidate") else "unassigned")
        result["gstin_role_conflicts"] = sorted(f for f in result["conflicting_fields"] if "gstin" in f)
        if result["gstin_role_conflicts"]:
            result["gstin_role_status"] = "ambiguous"
    pages = [r["page"] for r in records]
    result["source_pages"] = pages
    return result, pages


# Only these database-comparison fields trigger the trial fallback.
NATIVE_FALLBACK_FIELDS = ("invoice_number", "po_number", "lr_number", "amount")
FALLBACK_AMOUNT_BASES = {
    "taxable_value", "labelled_freight_or_taxable_value",
    "spatial_taxable_value", "freight_subtotal_tax_reconciliation",
    "rcm_freight_column_and_total", "rcm_native_charge_table_reconciliation", "rcm_native_single_freight_row_reconciliation", "rcm_scanned_ruled_row_reconciliation",
}


def native_invoice_fallback(doc, records, warnings):
    """Try one additional same-page two-pass OCR after native page merging.

    Keep existing native fields, never repair known conflicts or use a
    different document page to guess the invoice's missing fields.
    """
    merged, _ = merge_invoices(records, [])
    if not merged:
        return
    missing = [key for key in NATIVE_FALLBACK_FIELDS if merged.get(key) is None
               and not (key == "po_number" and merged.get("po_status") == "not_printed")]
    if not missing:
        return
    conflicts = set(merged.get("conflicting_fields", []))
    for record in records:
        conflicts.update(record["detail"].get("conflicting_fields", []))
    if conflicts.intersection(NATIVE_FALLBACK_FIELDS):
        return
    record = next((r for r in records
                   if r["detail"].get("ocr_method")=="native_pdf"
                   and not r["data"].get("invoice_continuation")), None)
    if record is None:
        return
    number = record["page"]
    detail = record["detail"]
    report = {"status": "attempted", "requested_fields": missing, "filled_fields": []}
    detail["native_ocr_fallback"] = report
    start = monotonic()
    try:
        page = doc[number-1]
        initial = timed_ocr(render(page),number,"native invoice fallback initial")
        if classify_scan(initial)[0] != "invoice":
            report["status"] = "ocr_page_type_unconfirmed"
            return
        ocr_detail = {"page":number,"ocr_lines":initial}
        ocr_warnings = []
        candidate = invoice_data(page,"",text_of(initial,config.MIN_SCORE),False,ocr_detail,ocr_warnings)
        report["ocr_evidence"] = ocr_detail
        if classify_scan(ocr_detail.get("retry_ocr_lines",[]))[0] != "invoice":
            report["status"] = "ocr_page_type_unconfirmed"
            return
        # A disagreement with reliable native fields is not resolved by
        # picking the OCR value. Leave the missing fields missing.
        compared = (*NATIVE_FALLBACK_FIELDS, "invoice_date")
        disagreements = [key for key in compared
                         if merged.get(key) is not None and candidate.get(key) is not None
                         and merged[key] != candidate[key]]
        disagreements += [key for key in ocr_detail.get("conflicting_fields",[]) if key in compared]
        if disagreements:
            report["status"] = "conflicting_readings"
            report["conflicting_fields"] = sorted(set(disagreements))
            warnings.append(f"Page {number}: native fallback OCR disagrees or is ambiguous; missing fields not replaced")
            return
        data = record["data"]
        for key in missing:
            if candidate.get(key) is None:
                continue
            if key=="amount":
                basis = candidate.get("amount_basis")
                if basis not in FALLBACK_AMOUNT_BASES:
                    continue
                if basis=="rcm_freight_column_and_total" and any(
                    r["data"].get("additional_fields",{}).get("rcm") is False for r in records
                ):
                    continue
            if data.get(key) is not None:
                continue
            data[key] = candidate[key]
            if key=="amount":
                data["amount_basis"]=candidate["amount_basis"]
            report["filled_fields"].append(key)
        report["status"] = "filled" if report["filled_fields"] else "no_agreed_missing_fields"
        if report["filled_fields"]:
            detail["field_source"] = detail.get("field_source","native PDF") + " and same-page two-pass OCR fallback"
    except Exception as exc:
        report["status"] = "unavailable"
        report["error_type"] = type(exc).__name__
        warnings.append(f"Page {number}: native invoice OCR fallback unavailable; manual review required")
    finally:
        report["elapsed_seconds"] = round(monotonic()-start,2)
        detail["elapsed_seconds"] = round(detail.get("elapsed_seconds",0)+report["elapsed_seconds"],2)


def merge_lrs(records, warnings):
    if not records:
        warnings.append("Independent LR page not found or unreadable")
        return {}, []

    numbers = {record["data"].get("lr_number") for record in records}
    if len(records) == 1:
        data = dict(records[0]["data"])
    elif None in numbers or len(numbers) != 1:
        warnings.append("Multiple LR pages contain conflicting or unreadable serial numbers; LR selection ambiguous")
        return {}, []
    else:
        data = dict(records[0]["data"])

    pages = [r["page"] for r in records]
    data["source_pages"] = pages
    exceptions = []
    for record in records:
        for item in record["data"].get("delivery_exception_candidates", []):
            exceptions.append({**item, "source_page":record["page"]})
    if exceptions:
        data["delivery_exception_candidates"] = exceptions
    return data, pages


def pick_support(records, label, warnings):
    """Do not assemble sender, reference or signature evidence from unrelated pages."""
    if len(records) > 1:
        warnings.append(f"Multiple {label} pages detected; no unique supporting document selected")
        return {}
    if records:
        result = dict(records[0]["data"])
        result["source_page"] = records[0]["page"]
        return result
    return {}


def page_check(records, key):
    values = [r["detail"]["visual_evidence"].get(key, "not_confirmed") for r in records]
    return "present" if values and all(value == "present" for value in values) else "not_confirmed"


def extract(path, supporting_document_type="auto", evidence_archive=None):
    visual_enabled = config.LOCAL_EVIDENCE or evidence_archive is not None
    started = monotonic()
    details = []
    warnings = []
    records = {"invoice": [], "lr": [], "confirmation_email": [], "receiving": [], "receiving_candidate": [], "email_continuation": [], "lr_reverse": [], "freight_detail": [], "unknown": []}

    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise DocumentError("Password-protected PDF cannot be read")
        page_count = len(doc)
        if not 1 <= page_count <= config.MAX_PAGES:
            raise DocumentError(f"PDF must contain 1 to {config.MAX_PAGES} pages (received {page_count})")

        process_count = min(page_count,config.MAX_PROCESS_PAGES)
        skipped_pages = list(range(process_count+1,page_count+1))
        if skipped_pages:
            warnings.append(f"Only first {process_count} PDF pages processed; remaining {len(skipped_pages)} page(s) not inspected.")
        for index in range(process_count):
            page=doc[index]
            start = monotonic()
            number = index + 1
            log.info("Page %s/%s processing started", number, page_count)
            native = page.get_text("text").strip()
            native_role = fields.classify(native)
            if config.SPATIAL_ENABLED:
                native_role = spatial.classify_aliases(native, native_role)
            annex = None
            if config.SPATIAL_ENABLED and native_role == "unknown" and len(native) >= 80:
                annex = freight_detail.read_page(page, native)
                if annex is not None:
                    native_role = "freight_detail"
            image = None
            ocr_image = None
            rotation = 0
            first = []
            strong_text = ""
            lr_candidate = {}
            # These document types have readable native text and do not need
            # expensive OCR merely because they appear after the first page.
            use_native = len(native) >= 80 and native_role in (
                "invoice", "confirmation_email", "email_continuation", "freight_detail"
            )

            if use_native:
                role = native_role
                combined = native
            else:
                image = render(page)
                first = timed_ocr(image, number, "initial")
                ocr_image, first, rotation = orientation.recover(image, first, classify_scan,
                    lambda patch, phase: timed_ocr(patch, number, phase))
                strong_text = text_of(first, config.MIN_SCORE)
                role, lr_candidate = classify_scan(first)
                if role == "lr_reverse" and native_role in ("lr", "unknown"):
                    use_native = False
                elif native_role != "unknown" and role not in ("unknown", native_role):
                    warnings.append(f"Page {number}: native text and OCR disagree on document type; page type not confirmed")
                    role = "unknown"
                elif native_role != "unknown":
                    role = native_role
                    use_native = len(native) >= 80
                combined = native if use_native else strong_text

            # Unknown pages containing date/reference hints can be inspected as
            # receiving candidates, but are never confirmed from page position.
            hint_lines = first
            receiving_hint = any(
                (line["score"] >= 0.55 and REFERENCE.search(line["text"].strip()))
                or (line["score"] >= config.MIN_SCORE and DATE.fullmatch(line["text"].strip()))
                for line in hint_lines
            )
            visual = {"status": "disabled"}
            inspect_visual = visual_enabled and role not in ("confirmation_email","email_continuation","freight_detail") and (
                evidence_archive is not None
                or role in ("invoice", "lr", "receiving")
                or role == "unknown" and receiving_hint
            )
            if visual_enabled and role in ("confirmation_email","email_continuation"):
                visual = {"status":"disabled","stamp_scope":"excluded_email_text"}
            if inspect_visual:
                try:
                    if image is None:
                        image = render(page)
                    visual_lines = native_lines(page, image) if use_native else orientation.original_coordinates(first, image, rotation)
                    def visual_crop(box):
                        # Rotated PDFs use the already-rendered coordinate space.
                        if page.rotation:
                            return image.crop(safe_box(box, image, 8))
                        return crop_number(page, image, box)
                    visual = inspect_scan(
                        image, visual_lines, config.MIN_SCORE,
                        visual_crop,
                        lambda patch, phase: timed_ocr(patch, number, phase),
                        receiving=role == "receiving" or role == "unknown" and receiving_hint,
                        read_stamp_text=getattr(evidence_archive, "read_stamp_text", True),
                    )
                except Exception as exc:
                    log.warning("Page %s local evidence unavailable: %s", number, type(exc).__name__)
                    visual = {"status": "unavailable", "authenticity": "not_verified"}
                    warnings.append(f"Page {number}: local stamp/signature evidence unavailable; manual review required")
            if image is not None and visual_enabled:
                try:
                    visual["pdf_signature_widgets"] = signature_widgets(page, image)
                except Exception as exc:
                    log.warning("Page %s signature widget locations unavailable: %s", number, type(exc).__name__)

            if role == "receiving" or role == "unknown" and receiving_hint:
                for key, value in text_evidence(orientation.original_coordinates(first, image, rotation), config.MIN_SCORE).items():
                    visual.setdefault(key, value)

            visual["presence_summary"] = presence_summary(visual)
            detail = {
                "page": number, "expected_type": "auto", "classification": role, "type": role,
                "ocr_method": "native_pdf" if use_native else "paddleocr",
                "native_text": native, "extracted_text": combined, "ocr_lines": first,
                "visual_evidence": visual, "retry_ocr_lines": [],
                "ocr_rotation_degrees": rotation, "ocr_coordinate_space": "upright_render" if rotation else "original_render",
            }
            data = {}
            if role == "invoice":
                data = invoice_data(page, native, strong_text, use_native, detail, warnings)
                if config.SPATIAL_ENABLED and use_native and (
                    not data.get("lr_number") or not data.get("lr_date")
                ):
                    same_page_annex = freight_detail.read_page(page, native)
                    if same_page_annex is not None:
                        detail["freight_detail"] = same_page_annex
                        records["freight_detail"].append({"page": number, "data": same_page_annex})
            elif role == "freight_detail":
                data = annex
                detail["field_source"] = "native freight detail table"
            elif role == "lr":
                data = lr_data(page, ocr_image if ocr_image is not None else image, lr_candidate, detail, warnings)
            elif role == "confirmation_email":
                data = fields.email_fields(combined)
                data["text"] = combined
                if data["email_purpose"] == "rate_approval_candidate":
                    warnings.append(f"Page {number}: freight rate approval email, not shipment delivery confirmation")
            elif role == "receiving" or role == "unknown" and receiving_hint:
                data = receiving_data(combined, visual, role)
                if role == "unknown" and (data["outward_reference_candidate"] or data["inward_reference_candidate"] or receiving_candidate_hint(visual)):
                    role = "receiving_candidate"
                    data["document_type_candidate"] = "receiving"

            if role in ("unknown", "receiving_candidate"):
                warnings.append(f"Page {number}: {role.replace('_', ' ')}; page type not confirmed")

            detail.update({
                "classification": role, "type": role, "text_length": len(combined),
                "elapsed_seconds": round(monotonic()-start, 2), "extracted_fields": data,
            })
            if evidence_archive is not None:
                try:
                    if image is None:
                        image = render(page)
                        visual["pdf_signature_widgets"] = signature_widgets(page, image)
                        visual["presence_summary"] = presence_summary(visual)
                    detail["evidence_images"] = evidence_archive.add_page(page, image, detail)
                except Exception as exc:
                    warnings.append(f"Page {number}: evidence image export incomplete; manual review required")
                    evidence_archive.omitted.append({"page": number, "reason": type(exc).__name__})
            records[role].append({"page": number, "data": data, "detail": detail})
            details.append(detail)
            log.info("Page %s/%s classified as %s in %.2fs", number, page_count, role, detail["elapsed_seconds"])

        if config.NATIVE_OCR_FALLBACK:
            native_invoice_fallback(doc, records["invoice"], warnings)

    invoice, invoice_sources = merge_invoices(records["invoice"], warnings)
    invoice = freight_detail.link_invoice(invoice, records["freight_detail"], warnings)
    invoice = resolve_linked_roles(invoice)
    lr, lr_sources = merge_lrs(records["lr"], warnings)
    email = pick_support(records["confirmation_email"], "confirmation email", warnings)

    # Prefer unambiguously classified receiving pages; lower-confidence data
    # is still available separately for diagnosis, not for approvals.
    unknown_receiving = [r for r in records["unknown"] if r["data"]]
    receiving_candidates = records["receiving_candidate"] + unknown_receiving
    receiving = pick_support(records["receiving"], "receiving", warnings)
    if not records["receiving"] and supporting_document_type != "confirmation_email":
        receiving = pick_support(receiving_candidates, "possible receiving", warnings)

    email_found = bool(records["confirmation_email"])
    receiving_found = bool(records["receiving"])
    if supporting_document_type == "receiving" and receiving_found:
        support_type = "receiving"
    elif supporting_document_type == "confirmation_email" and email_found:
        support_type = "confirmation_email"
    elif email_found and receiving_found:
        support_type = "mixed"
    elif receiving_found:
        support_type = "receiving"
    elif email_found:
        support_type = "confirmation_email"
    elif records["receiving_candidate"]:
        support_type = "receiving_candidate"
    elif records["unknown"]:
        support_type = "unknown"
    else:
        support_type = "missing"

    if supporting_document_type == "auto":
        if not (email_found or receiving_found):
            warnings.append("No confirmed supporting document found (receiving or confirmation email)")
    elif support_type != supporting_document_type:
        warnings.append(f"Required supporting document not confirmed: {supporting_document_type}")

    # Signature evidence must belong to a selected invoice, not an LR or
    # unrelated page. An ambiguous invoice selection has no signature pass.
    signature = inspect_pdf_signature(path, invoice_sources)
    signature_reads = []
    for record in records["invoice"]:
        if record["page"] not in invoice_sources:
            continue
        detail = record["detail"]
        fallback = detail.get("native_ocr_fallback", {}).get("ocr_evidence", {})
        for source in (detail, fallback):
            for key in ("ocr_lines", "retry_ocr_lines"):
                if source.get(key):
                    signature_reads.append((record["page"], source[key], "invoice_" + key))
    signature = merge_visible_ocr(signature, signature_reads)
    # A native invoice may have a raster-only signature appearance. At most
    # one extra bounded OCR pass, only on a selected native invoice page with
    # raster images and no embedded or already readable signature.
    if not signature.get("visible_signature_text") and not signature.get("signature_present"):
        try:
            with pymupdf.open(path) as signature_doc:
                for record in records["invoice"]:
                    if record["page"] not in invoice_sources or record["detail"].get("ocr_method") != "native_pdf":
                        continue
                    page = signature_doc[record["page"] - 1]
                    if not page.get_image_info():
                        continue
                    lines = timed_ocr(render(page, 2400), record["page"], "signature appearance")
                    signature = merge_visible_ocr(signature, [(record["page"], lines, "native_raster_ocr")])
                    break
        except Exception as exc:
            log.warning("Optional signature appearance OCR unavailable: %s", type(exc).__name__)
    raw_lr = lr.get("lr_number")
    invoice_lr = invoice.get("lr_number")
    exact = bool(raw_lr and invoice_lr and raw_lr == invoice_lr)
    if not exact:
        warnings.append("Invoice and scanned LR number not independently matched")

    invoice_pages = [r["page"] for r in records["invoice"]]
    lr_pages = [r["page"] for r in records["lr"]]
    approval_pages = [r["page"] for r in records["confirmation_email"]]
    receiving_pages = sorted(r["page"] for r in records["receiving"] + records["receiving_candidate"])

    result = {
        "success": bool(invoice),
        "status": "review_required",
        "page_count": page_count,
        "processed_page_count": process_count,
        "processed_pages": list(range(1,process_count+1)),
        "skipped_pages": skipped_pages,
        "invoice": invoice, "lr": lr, "confirmation_email": email, "receiving_document": receiving,
        "supporting_document_type": support_type,
        "expected_supporting_document_type": supporting_document_type,
        "invoice_pages": invoice_pages, "lr_pages": lr_pages, "approval_pages": approval_pages,
        "freight_detail_pages": [r["page"] for r in records["freight_detail"]],
        "lr_reverse_pages": [r["page"] for r in records["lr_reverse"]],
        "email_continuation_pages": [r["page"] for r in records["email_continuation"]],
        "rate_approval_candidate_pages": [
            r["page"] for r in records["confirmation_email"]
            if r["data"].get("email_purpose") == "rate_approval_candidate"
        ],
        "receiving_pages": receiving_pages,
        "confirmed_receiving_pages": [r["page"] for r in records["receiving"]],
        "candidate_receiving_pages": sorted(r["page"] for r in receiving_candidates),
        "unknown_pages": [r["page"] for r in records["unknown"]],
        "page_details": {"combined_file": details},
        "invoice_digital_signature": signature,
        "lr_number_match": {
            "invoice_lr_number": invoice_lr, "lr_serial_number": raw_lr,
            "lr_source_pages": lr_sources, "invoice_source_pages": invoice_sources,
            "freight_detail_source_pages": invoice.get("freight_detail_evidence", {}).get("source_pages", [])
                if invoice.get("freight_detail_evidence", {}).get("status") == "linked" else [],
            # Legacy fields refer specifically to page 2; use lr_serial_number for any position.
            "page_2_serial_number": raw_lr if 2 in lr_sources else None,
            "page_2_raw_ocr_serial_number": raw_lr if 2 in lr_sources else None,
            "exact_match": exact, "match": exact, "comparison_match": exact, "source": "independent LR OCR",
        },
        "checks": {
            "invoice_signature": "present" if signature.get("signature_present") else "not_confirmed",
            "invoice_signature_appearance": "visible" if signature.get("visible_signature_text") else "not_confirmed",
            "invoice_stamp": page_check(records["invoice"], "stamp_visible"),
            "lr_signature": page_check(records["lr"], "signature_visible"),
            "lr_stamp": page_check(records["lr"], "stamp_visible"),
            "email_authenticity": "not_verified" if email_found else "not_applicable",
            "receiving_stamp": receiving.get("stamp_visible", "not_confirmed") if receiving else ("not_confirmed" if receiving_found else "not_applicable"),
            "receiving_signature": receiving.get("signature_visible", "not_confirmed") if receiving else ("not_confirmed" if receiving_found else "not_applicable"),
        },
        "warnings": warnings,
        "visual_presence_by_page": [
            {"page": detail["page"], "classification": detail["classification"], **detail["visual_evidence"]["presence_summary"]}
            for detail in details
        ],
        "evidence_settings": {"local_visual_analysis_enabled": visual_enabled,
                              "evidence_archive_requested": evidence_archive is not None,
                              "stamp_signature_authenticity_verified": False},
        "elapsed_seconds": round(monotonic() - started, 2),
    }
    if invoice:
        try:
            tax_reconciliation.collect(result, path)
        except Exception as exc:
            # Preserve OCR results; tax evidence is informational, not an approval condition.
            invoice["tax_evidence"] = {"values": {}, "conflicts": ["tax_evidence_unavailable"],
                                       "source_pages": invoice_sources, "readings": []}
            warnings.append(f"Invoice tax evidence unavailable: {type(exc).__name__}")
    result["elapsed_seconds"] = round(monotonic() - started, 2)
    return result
