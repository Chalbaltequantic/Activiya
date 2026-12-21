"""Sequential, local-only extraction benchmark for a folder of vendor PDFs."""
import argparse
import json
from pathlib import Path
from time import monotonic

from . import config
from .pipeline import extract
from .stamp_evidence import StampEvidenceArchive, file_hash
from .ocr_engine import cache_fingerprint
from .ocr_cache import benchmark_cache


SUMMARY_FIELDS = (
    "invoice_number", "invoice_date", "po_number", "lr_number",
    "lr_date", "amount", "gross_amount"
)
CHECK_KEYS = (
    "invoice_signature", "invoice_stamp", "lr_signature", "lr_stamp",
    "receiving_stamp", "receiving_signature", "email_authenticity"
)
CHECK_VALUES = {"present", "not_confirmed", "not_verified", "not_applicable", "absent"}
FALLBACK_STATUSES = {
    "attempted", "ocr_page_type_unconfirmed", "conflicting_readings",
    "filled", "no_agreed_missing_fields", "unavailable"
}


def redacted_item(number, item, result):
    """Summarize field presence without disclosing values, paths or OCR text."""
    invoice = item.get("invoice", {})
    status = item.get("status")
    checks = item.get("checks", {})
    report = {
        "document": f"{number:03d}",
        "status": status if status in {
            "review_required", "read_failed", "execution_error", "valid",
            "invalid", "extracted", "verified", "failed"
        } else "unknown",
        "success": item.get("success") is True,
        "fields_present": {k: invoice.get(k) not in (None, "") for k in SUMMARY_FIELDS},
        "conflicting_fields": [k for k in SUMMARY_FIELDS if k in (invoice.get("conflicting_fields") or [])],
        "gstin_count": len(invoice.get("gstins_found") or []),
        "independent_lr_present": item.get("independent_lr") not in (None, ""),
        "lr_exact_match": item.get("lr_exact_match") is True,
        "signed_pdf_field": item.get("signed_pdf_field") is True,
        "checks": {k: checks[k] if checks.get(k) in CHECK_VALUES else "not_reported" for k in CHECK_KEYS},
        "warnings_count": len(item.get("warnings") or []),
        "elapsed_seconds": item["elapsed_seconds"],
        "native_fallback": [], "scanned_table_recovery": [], "handwriting_retry": []
    }
    full_invoice = (result or {}).get("invoice") or {}
    report["po_status"] = "not_printed" if full_invoice.get("po_status") == "not_printed" else "not_reported"
    report["rotated_pages"] = [d["page"] for d in (result or {}).get("page_details",{}).get("combined_file",[])
                               if d.get("ocr_rotation_degrees") in (90,270)]
    annex = invoice.get("freight_detail_evidence") or {}
    report["freight_detail"] = {
        "status": annex.get("status") if annex.get("status") in {
            "linked", "unlinked", "ambiguous", "conflict"
        } else "not_detected",
        "fields_filled": [k for k in ("lr_number", "lr_date") if k in annex.get("fields_filled", [])],
    }
    for detail in (result or {}).get("page_details", {}).get("combined_file", []):
        recovery=detail.get("scanned_table_recovery")
        if recovery:
            report["scanned_table_recovery"].append({
                "page":detail["page"],
                "recovered_fields":[k for k in SUMMARY_FIELDS if k in recovery.get("recovered",{})],
                "conflicting_fields":[k for k in SUMMARY_FIELDS if k in recovery.get("conflicts",[])],
            })
        handwriting=detail.get("handwriting_retry")
        if handwriting:
            report["handwriting_retry"].append({
                "page":detail["page"],"confirmed":handwriting.get("confirmed") is True,
            })
        trial = detail.get("native_ocr_fallback")
        if trial:
            report["native_fallback"].append({
                "page": detail["page"],
                "status": trial.get("status") if trial.get("status") in FALLBACK_STATUSES else "unknown",
                "filled_fields": [k for k in SUMMARY_FIELDS if k in trial.get("filled_fields", [])]
            })
    return report


def run(folder, output, evidence=False, limit=20, redacted_summary=False, ocr_cache_dir=None):
    if ocr_cache_dir is not None:
        cache_path=Path(ocr_cache_dir).resolve()
        source=Path(folder).resolve()
        destination=Path(output).resolve()
        if cache_path==source or cache_path==destination or source in cache_path.parents or destination in cache_path.parents:
            raise ValueError("Use a separate private OCR cache directory")
        with benchmark_cache(cache_path,cache_fingerprint()) as cache:
            summary=_run(folder,output,evidence,limit,redacted_summary)
            print(f"Local OCR cache: {cache.hits} hits, {cache.misses} new OCR calls.",flush=True)
            return summary
    return _run(folder,output,evidence,limit,redacted_summary)


def _run(folder, output, evidence=False, limit=20, redacted_summary=False):
    folder=Path(folder).resolve()
    output=Path(output).resolve()
    if not folder.is_dir():
        raise ValueError("Input directory does not exist")
    if output==folder:
        raise ValueError("Use a separate output directory")
    files=sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower()==".pdf"),key=lambda p:(p.name.casefold(),p.name))
    if not files:
        raise ValueError("No PDF files in input directory")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory must be empty; use a new folder for every run")
    output.mkdir(parents=True,exist_ok=True)
    summary=[]
    redacted=[]
    for number,path in enumerate(files[:limit],1):
        key=f"{number:03d}"
        started=monotonic()
        result=None
        print(f"[{number}/{min(len(files),limit)}] Processing {path.name}",flush=True)
        try:
            if path.stat().st_size>config.MAX_BYTES:
                raise ValueError("PDF exceeds configured file size limit")
            archive=StampEvidenceArchive(source_hash=file_hash(path)) if evidence else None
            result=extract(path,"auto",evidence_archive=archive)
            if archive is not None:
                (output/f"{key}_evidence.zip").write_bytes(archive.finish(result))
            (output/f"{key}_result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
            invoice=result.get("invoice",{})
            item={"file":path.name,"result_file":f"{key}_result.json",
                  "evidence_file":f"{key}_evidence.zip" if evidence else None,
                  "success":result.get("success"),"status":result.get("status"),
                  "invoice":{k:invoice.get(k) for k in ("invoice_number","invoice_date","po_number","lr_number","lr_date","amount","gross_amount","gstins_found","conflicting_fields")},
                  "independent_lr":result.get("lr",{}).get("lr_number"),
                  "lr_exact_match":result.get("lr_number_match",{}).get("exact_match"),
                  "signed_pdf_field":result.get("invoice_digital_signature",{}).get("signature_present"),
                  "checks":result.get("checks",{}),
                  "processed_pages":result.get("processed_pages"),"skipped_pages":result.get("skipped_pages"),
                  "warnings":result.get("warnings",[])}
        except Exception as exc:
            item={"file":path.name,"success":False,"status":"execution_error","error_type":type(exc).__name__}
        item["elapsed_seconds"]=round(monotonic()-started,2)
        summary.append(item)
        (output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
        if redacted_summary:
            redacted.append(redacted_item(number,item,result))
            (output/"redacted_summary.json").write_text(
                json.dumps(redacted,ensure_ascii=False,indent=2),encoding="utf-8")
        print(f"  {item['status']}, {item['elapsed_seconds']:.2f}s",flush=True)
    print(f"Completed {len(summary)} file(s). Results remain local: {output}",flush=True)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir",required=True)
    parser.add_argument("--output-dir",required=True)
    parser.add_argument("--evidence",action="store_true")
    parser.add_argument("--limit",type=int,default=20)
    parser.add_argument("--redacted-summary",action="store_true")
    parser.add_argument("--ocr-cache-dir",help="Private local directory for raw OCR cache (never share this folder)")
    args=parser.parse_args()
    if not 1<=args.limit<=100:
        parser.error("--limit must be between 1 and 100")
    run(args.input_dir,args.output_dir,args.evidence,args.limit,args.redacted_summary,args.ocr_cache_dir)


if __name__=="__main__":
    main()
