"""Business-facing assessment in one OCR pass. No database or network calls."""
import base64
import io
import json
import re
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageOps
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from . import config
from .freight_detail import AMOUNT_BASES
from .fields import amount_value
from .pipeline import extract
from .stamp_evidence import StampEvidenceArchive, file_hash
from .offline_signature import verify_integrity


class FreightExpected(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    invoice_number: str = Field(min_length=1, max_length=80)
    po_number: str = Field(min_length=1, max_length=80)
    lr_number: str = Field(min_length=1, max_length=80)
    freight_amount: str = Field(min_length=1, max_length=40, description="Approved taxable freight amount from bill_data_upload.a_amount, excluding GST")
    vendor_code: str = Field(default="", max_length=80)
    site_code: str = Field(default="", max_length=80)


def ink_mask(image):
    """Small, centered mark silhouette for reference ranking, not authentication."""
    gray = ImageOps.grayscale(image)
    gray.thumbnail((400,400))
    ink = np.asarray(gray) < 160
    ys, xs = np.nonzero(ink)
    if len(xs) < 20:
        return None
    crop = Image.fromarray((ink[ys.min():ys.max()+1,xs.min():xs.max()+1]*255).astype(np.uint8))
    crop.thumbnail((88,88))
    canvas = Image.new("L",(96,96))
    canvas.paste(crop,((96-crop.width)//2,(96-crop.height)//2))
    return np.asarray(canvas) >= 128


def reference_scores(archive, expected):
    if not config.STAMP_REFERENCE_DIR:
        return {"status":"not_configured","matches":[]}
    root = Path(config.STAMP_REFERENCE_DIR).resolve()
    references = []
    for role, code in (("vendor",expected.vendor_code),("site",expected.site_code)):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",code):
            continue
        folder = root / role / code
        if not folder.is_dir() or not folder.resolve().is_relative_to(root):
            continue
        for path in sorted(folder.glob("*.png"))[:10]:
            if path.is_file() and path.resolve().is_relative_to(root) and path.stat().st_size <= 2_000_000:
                try:
                    with Image.open(path) as image:
                        if image.width*image.height > 4_000_000:
                            continue
                        mask = ink_mask(image)
                        if mask is not None:
                            references.append((role,path.name,mask))
                except (OSError,ValueError):
                    continue
    if not references:
        return {"status":"no_registered_reference","matches":[]}
    matches = []
    for filename,value in archive.files.items():
        with Image.open(io.BytesIO(value)) as image:
            candidate = ink_mask(image)
        if candidate is None:
            continue
        for role,name,ref in references:
            union = np.count_nonzero(candidate | ref)
            score = np.count_nonzero(candidate & ref)/max(1,union)
            matches.append({"candidate":filename,"reference_role":role,"reference":name,
                            "similarity":round(float(score),4)})
    return {"status":"ranked_candidates_only" if matches else "no_comparable_candidate",
            "matches":sorted(matches,key=lambda item:item["similarity"],reverse=True)[:20],
            "note":"Uncalibrated silhouette similarity is not proof of stamp presence or authenticity."}


def assess_fields(data, expected):
    invoice = data.get("invoice") or {}
    lr = data.get("lr") or {}
    checks = {}
    reasons = []
    for key, label, wanted in (
        ("invoice_number","Invoice number",expected.invoice_number),
        ("po_number","Freight PO",expected.po_number),
        ("lr_number","Invoice LR number",expected.lr_number),
    ):
        actual = invoice.get(key)
        checks[key] = isinstance(actual,str) and bool(actual.strip()) and actual.strip()==wanted.strip()
        if not checks[key] and key == "po_number" and invoice.get("po_status") == "not_printed" and not actual:
            reasons.append("Freight PO not printed on invoice (blank or dash).")
        elif not checks[key]:
            reasons.append(f"{label} {'not extracted' if not actual else 'mismatch: database '+wanted+', OCR '+str(actual)}.")
    actual = amount_value(invoice.get("amount"))
    given = amount_value(expected.freight_amount)
    # Taxable value is the sole monetary approval check. Grand total, tax
    # arithmetic and round-off are not approval conditions.
    basis_confirmed = invoice.get("amount_basis") in AMOUNT_BASES and "amount" not in (invoice.get("conflicting_fields") or [])
    checks["amount"] = basis_confirmed and actual is not None and given is not None and actual == given
    if not checks["amount"]:
        if given is None:
            reasons.append("Approved taxable freight amount (a_amount) missing or invalid in database.")
        elif actual is None or not basis_confirmed:
            reasons.append("Taxable freight amount not found, unreadable or ambiguous; grand total is not substituted.")
        else:
            reasons.append(f"Taxable amount mismatch: database {given}, OCR {actual}.")
    gstins = {str(gstin).strip().upper() for gstin in invoice.get("gstins_found") or []
              if re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", str(gstin).strip().upper())}
    checks["gstin_present"] = len(gstins) >= 2
    if not checks["gstin_present"]:
        reasons.append("Vendor and customer GSTINs must both be readable on invoice.")
    # Exact master matches are checked in Laravel, never inferred in Python.
    checks["digital_signature_present"] = data.get("invoice_digital_signature",{}).get("signature_present") is True
    checks["independent_lr"] = (lr.get("lr_number")==expected.lr_number.strip()
                                 and data.get("lr_number_match",{}).get("exact_match") is True)
    if not checks["independent_lr"]:
        reasons.append("Independent scanned LR number not read or does not exactly match.")
    annex = invoice.get("freight_detail_evidence") or {}
    if annex and annex.get("status") != "linked":
        reasons.extend(w for w in data.get("warnings", []) if w.startswith("Freight detail:"))
        if not any(r.startswith("Freight detail:") for r in reasons):
            reasons.append("Freight detail: annexure could not be linked unambiguously.")
    if data.get("success") is not True:
        reasons.insert(0,"Invoice could not be extracted.")
    if not reasons and lr.get("delivery_exception_candidates"):
        return {"status":"review_required","checks":checks,
                "reasons":["Possible delivery discrepancy in scanned LR remarks; manual review required."]}
    return {"status":"valid" if not reasons else "invalid","checks":checks,"reasons":reasons}


def assess(path, expected):
    source = file_hash(path)
    archive = StampEvidenceArchive(source_hash=source,max_bytes=2*1024*1024,max_files=20)
    data = extract(path, "auto", evidence_archive=archive)
    signature = data.get("invoice_digital_signature") or {}
    integrity = verify_integrity(path, signature.get("signature_field_names") or [])
    zip_bytes = archive.finish(data, signature_verification=integrity)
    with ZipFile(io.BytesIO(zip_bytes)) as z:
        manifest = json.loads(z.read("manifest.json"))
    fields = assess_fields(data,expected)
    comparison = reference_scores(archive,expected)
    notes = []
    if integrity["status"] != "integrity_valid":
        notes.append("PDF signature integrity/trust has not been established.")
    lr_pages = [page for page in manifest["pages"] if page.get("classification") == "lr"]
    stamp_flags = [page.get("stamp_candidate_detected") for page in lr_pages]
    lr_stamp_status = ("candidate_detected" if True in stamp_flags else
                       "not_detected" if stamp_flags and all(flag is False for flag in stamp_flags)
                       and not data.get("skipped_pages") else "unavailable")
    if lr_stamp_status == "candidate_detected":
        notes.append("LR stamp candidate detected; actual stamp presence/identity is not confirmed.")
    else:
        notes.append("LR stamp not found/readable or inspection unavailable.")
    if data.get("supporting_document_type") not in ("confirmation_email","receiving"):
        notes.append("Supporting document type is not confirmed.")
    if data.get("skipped_pages"):
        notes.append("PDF pages beyond the processing limit were not inspected.")
    return {
        "engine":"agentic-v3.0.5","success":data.get("success") is True,
        "source_pdf_sha256":source, "page_count":data["page_count"],
        "processed_page_count":data.get("processed_page_count",data["page_count"]),"skipped_pages":data.get("skipped_pages",[]),
        "invoice":data["invoice"],"lr":data["lr"],"lr_number_match":data["lr_number_match"],
        "invoice_digital_signature":signature,"signature_integrity":integrity,
        "lr_stamp_status":lr_stamp_status,
        "supporting_document_type":data.get("supporting_document_type"),
        "checks":data["checks"],"field_validation":fields,
        "evidence":manifest,"stamp_reference_comparison":comparison,
        "evidence_archive_base64":base64.b64encode(zip_bytes).decode("ascii"),
        "evidence_archive_sha256":sha256(zip_bytes).hexdigest(),
        "notes":notes,"elapsed_seconds":data["elapsed_seconds"],
    }
