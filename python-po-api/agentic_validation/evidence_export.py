"""Local, request-scoped page previews and evidence crops; no public storage."""
from io import BytesIO
import json
import math
from zipfile import ZipFile, ZIP_DEFLATED

import pymupdf
from PIL import ImageDraw

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_FILES = 240


def pixel_box(page, image, rect):
    """Convert unrotated PDF coordinates into rendered page coordinates."""
    rect = pymupdf.Rect(rect) * page.rotation_matrix
    rect &= page.rect
    if rect.is_empty or rect.is_infinite:
        return None
    sx, sy = image.width / page.rect.width, image.height / page.rect.height
    return [
        max(0, math.floor((rect.x0 - page.rect.x0) * sx)),
        max(0, math.floor((rect.y0 - page.rect.y0) * sy)),
        min(image.width, math.ceil((rect.x1 - page.rect.x0) * sx)),
        min(image.height, math.ceil((rect.y1 - page.rect.y0) * sy)),
    ]


def native_lines(page, image):
    """Use native text locations rather than OCR the invoice again."""
    groups = {}
    for word in page.get_text("words"):
        groups.setdefault((word[5], word[6]), []).append(word)
    lines = []
    for words in groups.values():
        rect = pymupdf.Rect(words[0][:4])
        for word in words[1:]:
            rect |= pymupdf.Rect(word[:4])
        box = pixel_box(page, image, rect)
        if box:
            x1, y1, x2, y2 = box
            lines.append({
                "text": " ".join(w[4] for w in words), "score": 1.0,
                "polygon": [[x1,y1],[x2,y1],[x2,y2],[x1,y2]],
                "source": "native_pdf_text",
            })
    return lines


def signature_widgets(page, image):
    """A PDF filled signature widget is structural evidence, not trust validation."""
    result = []
    for widget in page.widgets() or []:
        if widget.field_type != pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
            continue
        box = pixel_box(page, image, widget.rect)
        item = {
            "box": box,
            "field_name": widget.field_name,
            "signed": getattr(widget, "is_signed", False) is True,
            "authenticity": "not_verified",
            "declared_signer_name": None,
            "declared_signing_time": None,
        }
        # Read optional, untrusted PDF signature-dictionary metadata as text.
        # Do not expose the binary signature contents or infer certificate trust.
        for field, key in (("declared_signer_name", "V/Name"), ("declared_signing_time", "V/M")):
            try:
                kind, value = page.parent.xref_get_key(widget.xref, key)
                if kind == "string":
                    item[field] = value
            except Exception:
                pass
        result.append(item)
    return result


def safe_box(box, image, margin=0):
    if not box or len(box) != 4:
        return None
    x1, y1, x2, y2 = box
    x1, y1 = max(0, int(x1)-margin), max(0, int(y1)-margin)
    x2, y2 = min(image.width, math.ceil(x2)+margin), min(image.height, math.ceil(y2)+margin)
    return [x1,y1,x2,y2] if x2 > x1 and y2 > y1 else None


class EvidenceArchive:
    def __init__(self, max_bytes=MAX_IMAGE_BYTES, max_files=MAX_IMAGE_FILES):
        self.max_bytes = max_bytes
        self.max_files = max_files
        self.image_bytes = 0
        self.files = {}
        self.pages = []
        self.omitted = []

    def add_image(self, path, image, kind, box=None, source=None):
        if len(self.files) >= self.max_files:
            self.omitted.append({"file": path, "reason": "image_count_limit"})
            return None
        buf = BytesIO()
        image.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
        value = buf.getvalue()
        if self.image_bytes + len(value) > self.max_bytes:
            self.omitted.append({"file": path, "reason": "image_byte_limit"})
            return None
        self.files[path] = value
        self.image_bytes += len(value)
        return {"file": path, "kind": kind, "source_box": box,
                "source": source, "width": image.width, "height": image.height,
                "bytes": len(value)}

    def add_page(self, page, image, detail):
        number = detail["page"]
        role = detail["classification"]
        folder = f"page_{number:03d}_{role}"
        visual = detail["visual_evidence"]
        regions = []
        for key, kind in (("stamp_candidate_regions", "stamp_candidate"),
                          ("signature_candidate_regions", "signature_candidate"),
                          ("unclassified_ink_regions", "unclassified_ink"),
                          ("pdf_signature_widgets", "pdf_signature_field")):
            for region in visual.get(key, [])[:4]:
                regions.append((kind, region))
        for date in visual.get("date_candidates", [])[:2]:
            for reading in date["readings"][:2]:
                regions.append(("receiving_date_candidate", reading))
        for reading in visual.get("reference_readings", []):
            if reading.get("pass") == "initial":
                regions.append(("receiving_reference_candidate", reading))
                break
        data = detail.get("extracted_fields") or {}
        serial = data.get("serial_number_evidence", {}).get("candidates", [])
        if serial and serial[0].get("number_box"):
            regions.append(("lr_serial_candidate", {"box": serial[0]["number_box"], "kind": "initial_ocr"}))

        page_files = []
        preview = self.add_image(f"{folder}/page.jpg", image, "page_preview")
        if preview:
            page_files.append(preview)
        annotated = image.copy()
        draw = ImageDraw.Draw(annotated)
        counts = {}
        colors = {"stamp_candidate": "#1266d4", "signature_candidate": "#d12934",
                  "pdf_signature_field": "#147c45", "unclassified_ink": "#9656af"}
        for kind, region in regions:
            box = safe_box(region.get("box"), image)
            if not box:
                continue
            count = counts.get(kind, 0) + 1
            counts[kind] = count
            color = colors.get(kind, "#c57600")
            draw.rectangle(box, outline=color, width=3)
            draw.text((box[0]+2,max(0,box[1]-12)), f"{kind} {count}", fill=color, stroke_fill="white", stroke_width=1)
            expanded = safe_box(box, image, margin=max(8, int((box[3]-box[1])*.12)))
            meta = self.add_image(f"{folder}/{kind}_{count:02d}.jpg", image.crop(expanded),
                                  kind, expanded, region.get("kind") or "document_evidence")
            if meta:
                meta["candidate_box"] = box
                if kind == "pdf_signature_field":
                    meta["signed"] = region.get("signed", False)
                page_files.append(meta)
        if counts:
            marked = self.add_image(f"{folder}/annotated.jpg", annotated, "annotated_preview")
            if marked:
                page_files.append(marked)

        self.pages.append({"page": number, "classification": role,
                           "coordinate_space": "rendered_page_pixels",
                           "page_size": list(image.size), "images": page_files})
        return [item["file"] for item in page_files]

    def finish(self, result):
        manifest = {
            "pages": self.pages, "image_count": len(self.files),
            "image_bytes": self.image_bytes, "omitted_images": self.omitted,
            "note": "Candidate crops assist local review. No seal or handwritten signature authenticity is verified.",
        }
        buffer = BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            archive.writestr("result.json", json.dumps(result, ensure_ascii=False, indent=2))
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for name, data in self.files.items():
                archive.writestr(name, data)
        return buffer.getvalue()
