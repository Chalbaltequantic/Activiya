"""Compact, local evidence archive for later review and comparison."""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED

import pymupdf
from PIL import Image

from .evidence_export import EvidenceArchive, safe_box
from .local_evidence import presence_summary
from .signature_checker import visible_signature_details, declared_date


def file_hash(path):
    digest = sha256()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def stamp_crop(page, image, box):
    """Render the original crop at higher resolution without altering its ink."""
    if page is None or page.rotation:
        return image.crop(box)
    sx = page.rect.width / image.width
    sy = page.rect.height / image.height
    clip = pymupdf.Rect(
        page.rect.x0 + box[0] * sx, page.rect.y0 + box[1] * sy,
        page.rect.x0 + box[2] * sx, page.rect.y0 + box[3] * sy,
    )
    scale = min(300 / 72, 1600 / max(clip.width, clip.height))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def inside_signature(box, widgets):
    """Avoid exporting a PDF signature-field appearance as stamp evidence."""
    x1, y1, x2, y2 = box
    area = (x2 - x1) * (y2 - y1)
    for widget in widgets:
        if not widget.get("box"):
            continue
        a, b, c, d = widget["box"]
        overlap = max(0, min(c, x2) - max(a, x1)) * max(0, min(d, y2) - max(b, y1))
        if overlap >= .85 * area:
            return True
    return False


def page_signature(detail):
    visual = detail["visual_evidence"]
    widgets = visual.get("pdf_signature_widgets")
    text = visible_signature_details(detail.get("native_text") or "")
    text_source = "native_pdf_text" if text["visible_signature_text"] else None
    if not text["visible_signature_text"]:
        text = visible_signature_details(detail.get("extracted_text") or "")
        if text["visible_signature_text"]:
            text_source = "ocr_or_extracted_visible_text"
    time_source="visible_signature_text" if text["signed_at"] else None
    declared={date for w in (widgets or []) if w.get("signed") and (date:=declared_date(w.get("declared_signing_time")))}
    if not text["signed_at"] and len(declared)==1:
        text["signed_at"]=next(iter(declared))
        time_source="unverified_pdf_metadata"
    present = any(w.get("signed") for w in widgets) if widgets is not None else None
    if present is True:
        status = "signed_pdf_field_detected"
    elif text["visible_signature_text"]:
        status = "visible_text_only"
    elif present is False:
        status = "no_signed_pdf_field_detected"
    else:
        status = "inspection_unavailable"
    return {
        "digital_signature_exists": present,
        "digital_signature_status": status,
        "signature_fields": [
            {"field_name": w.get("field_name"), "signed": w.get("signed", False),
             "declared_signer_name": w.get("declared_signer_name"),
             "declared_signing_time": w.get("declared_signing_time")}
            for w in (widgets or [])
        ],
        "visible_text_source": text_source,
        "signed_at_source": time_source,
        **text,
        "cryptographic_status": "not_verified",
    }


class StampEvidenceArchive(EvidenceArchive):
    read_stamp_text = False  # PNG evidence is sufficient; avoid an extra OCR pass.
    def __init__(self, source_hash=None, **kwargs):
        super().__init__(**kwargs)
        self.source_hash = source_hash

    def add_image(self, path, image, kind, box=None, source=None):
        # Store lossless PNG crops for repeatable local comparisons.
        if len(self.files) >= self.max_files:
            self.omitted.append({"file": path, "reason": "image_count_limit"})
            return None
        buffer = BytesIO()
        image.convert("RGB").save(buffer, format="PNG")
        value = buffer.getvalue()
        if self.image_bytes + len(value) > self.max_bytes:
            self.omitted.append({"file": path, "reason": "image_byte_limit"})
            return None
        self.files[path] = value
        self.image_bytes += len(value)
        return {
            "file": path, "kind": kind, "source_box": box, "source": source,
            "width": image.width, "height": image.height, "bytes": len(value),
            "sha256": sha256(value).hexdigest(),
        }

    def add_page(self, page, image, detail):
        number = detail["page"]
        role = detail["classification"]
        visual = detail["visual_evidence"]
        widgets = visual.get("pdf_signature_widgets") or []
        images = []
        candidates = []
        for region in ([] if role in ("confirmation_email","email_continuation") else visual.get("stamp_candidate_regions", [])):
            box = safe_box(region.get("box"), image)
            if box and not inside_signature(box, widgets) and box not in [r[0] for r in candidates]:
                candidates.append((box, region))
        for index, (box, region) in enumerate(candidates, 1):
            path = f"stamps/page_{number:03d}_{role}_candidate_{index:02d}.png"
            if index > 4:
                self.omitted.append({"file": path, "reason": "per_page_candidate_limit"})
                continue
            expanded = safe_box(box, image, margin=max(8, int((box[3] - box[1]) * .12)))
            try:
                crop = stamp_crop(page, image, expanded)
                item = self.add_image(path, crop, "stamp_candidate", expanded, region.get("kind"))
                if item:
                    item["candidate_box"] = box
                    images.append(item)
            except Exception as exc:
                self.omitted.append({"file": path, "reason": type(exc).__name__})
        initial_state = presence_summary(visual)["stamp"]["status"]
        if role in ("confirmation_email","email_continuation"):
            initial_state="not_checked"
        detected = bool(candidates) if initial_state not in ("not_checked", "unavailable") else None
        self.pages.append({
            "page": number,
            "classification": role,
            "coordinate_space": "rendered_page_pixels",
            "page_size": list(image.size),
            "stamp_exists": None,
            "stamp_candidate_detected": detected,
            "stamp_status": "candidate_detected" if detected else "not_detected" if detected is False else initial_state,
            "stamp_authenticity": "not_verified",
            "stamp_candidate_count": len(candidates),
            "stamp_images": images,
            "digital_signature": page_signature(detail),
        })
        return [item["file"] for item in images]

    def finish(self, result, signature_verification=None):
        # Preserve unavailable pages in the summary, not as fabricated negatives.
        by_number = {page["page"]: page for page in self.pages}
        for detail in result.get("page_details", {}).get("combined_file", []):
            if detail["page"] not in by_number:
                by_number[detail["page"]] = {
                    "page": detail["page"], "classification": detail["classification"],
                    "stamp_exists": None, "stamp_candidate_detected": None,
                    "stamp_status": "unavailable", "stamp_authenticity": "not_verified",
                    "stamp_images": [], "digital_signature": page_signature(detail),
                }
        pages = sorted(by_number.values(), key=lambda page: page["page"])
        stamp_values = [p["stamp_candidate_detected"] for p in pages]
        signature_values = [p["digital_signature"]["digital_signature_exists"] for p in pages]
        def combined(values):
            return True if True in values else False if not result.get("skipped_pages") and values and all(v is False for v in values) else None

        manifest = {
            "source_pdf_sha256": self.source_hash,
            "page_count": result.get("page_count", len(pages)),
            "processed_page_count":result.get("processed_page_count",len(pages)),
            "skipped_pages":result.get("skipped_pages",[]),
            "evidence_scope":"processed_pages_only",
            "stamp_exists": None,
            "stamp_candidate_detected": combined(stamp_values),
            "stamp_authenticity": "not_verified",
            "digital_signature_exists": combined(signature_values),
            "digital_signature_authenticity": "not_verified",
            "pages": pages, "image_count": len(self.files), "image_bytes": self.image_bytes,
            "omitted_images": self.omitted,
            "note": "Only possible stamp crops are exported. Stamp presence and signature trust are not authenticated. A false candidate flag does not prove a stamp is absent. The signature flag refers to detected signed PDF fields, not printed signature labels.",
        }
        report = [
            "Digital signature evidence (PDF fields and visible text)",
            f"Source PDF SHA-256: {self.source_hash or 'Unavailable'}",
            "Cryptographic authenticity: NOT VERIFIED",
            "",
        ]
        appearance = result.get("invoice_digital_signature") or {}
        if appearance.get("visible_signature_text"):
            manifest["invoice_signature_appearance"] = {
                "visible": True,
                "signer_name": appearance.get("signer_name"),
                "signature_text": appearance.get("signature_text"),
                "source_page": appearance.get("visible_signature_page"),
                "source": appearance.get("visible_signature_source"),
                "authenticity": "not_verified",
            }
            report.extend(["Selected invoice visible signature evidence:",
                           json.dumps(manifest["invoice_signature_appearance"], ensure_ascii=False, indent=2), ""])
        if signature_verification is not None:
            manifest["invoice_signature_verification"] = signature_verification
            report.extend(["Local invoice signature verification:",
                           json.dumps(signature_verification, ensure_ascii=False, indent=2),
                           "Online revocation and signer authorization are not verified.", ""])
        for page in pages:
            signature = page["digital_signature"]
            report.extend([
                f"Page {page['page']} ({page['classification']})",
                f"Status: {signature['digital_signature_status']}",
                f"Signed PDF field detected: {signature['digital_signature_exists']}",
                "Fields: " + (", ".join(f"{f['field_name']} (signed={f['signed']})" for f in signature["signature_fields"]) or "None"),
                f"Visible signer name: {signature['signer_name'] or 'Not extracted'}",
                f"Signing date/time (unverified): {signature['signed_at'] or 'Not extracted'}",
                f"Signing date/time source: {signature.get('signed_at_source') or 'Unavailable'}",
                f"Visible signature text: {signature['signature_text'] or 'Not extracted'}",
                f"Visible text source: {signature['visible_text_source'] or 'Unavailable'}",
            ])
            for field in signature["signature_fields"]:
                report.extend([
                    f"PDF field: {field['field_name']}",
                    f"Declared signer (unverified): {field['declared_signer_name'] or 'Not supplied'}",
                    f"Declared signing time (unverified): {field['declared_signing_time'] or 'Not supplied'}",
                ])
            report.append("")
        buffer = BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            archive.writestr("digital_signature.txt", "\n".join(report))
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for name, value in self.files.items():
                archive.writestr(name, value)
        return buffer.getvalue()
