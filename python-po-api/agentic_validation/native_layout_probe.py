"""Local, redacted native PDF layout diagnostics; never export raw values or filenames."""
import argparse
import json
from pathlib import Path
import re

import pymupdf

from . import fields, spatial_extractor as spatial


def token_kind(value):
    if spatial.parse_date(value):
        return "date"
    if spatial.typed(value, "gstin"):
        return "gstin"
    if re.fullmatch(r"[0-9]+", value):
        return "digits"
    if spatial.typed(value, "money"):
        return "money"
    if spatial.typed(value, "identifier"):
        return "identifier"
    if re.fullmatch(r"[:=#/.,-]+", value):
        return "separator"
    return "other"


def inspect_page(page, number, summary_only=False):
    angle=spatial.native_orientation(page)
    words = spatial.native_words(page,angle)
    text = page.get_text("text")
    output_rows = []
    for row in ([] if summary_only else spatial.rows(words)):
        anchors = spatial.labels(row, "invoice")
        spans = {start: (stop, field, spatial.norm(label))
                 for start, stop, field, label in anchors}
        cells = []
        i = 0
        while i < len(row):
            if i in spans:
                stop, field, alias = spans[i]
                # Only dictionary labels, never arbitrary document text.
                known = (alias in spatial.ALL_INDEX or alias in spatial.MARKERS
                         or alias in spatial.CONTEXTUAL_DATES)
                if known:
                    cells.append({"alias": alias, "field": field,
                                  "box": spatial.union_box(row[i:stop])})
                    i = stop
                    continue
            word = row[i]
            cells.append({"kind": token_kind(word.text), "box": [round(v, 1) for v in word.box]})
            i += 1
        output_rows.append(cells)
    parsed = spatial.parse_native(page)
    rect=page.rect*page.derotation_matrix
    size=[round(rect.width,1),round(rect.height,1)]
    if angle in (90,270):
        size.reverse()
    report = {
        "page": number,
        "classification": spatial.classify_aliases(text, fields.classify(text)),
        "page_size": size,
        "native_text_rotation_degrees": angle,
        "word_count": len(words),
        "filled_fields": sorted(k for k,v in parsed["fields"].items() if v is not None),
        "conflicting_fields": parsed["conflicting_fields"],
        "field_methods": {k: sorted({r["method"] for r in readings})
                          for k,readings in parsed["evidence"].items()},
    }
    if not summary_only:
        report["rows"]=output_rows
    return report


def native_invoice_report(doc, max_pages):
    """Run the production native invoice branch without rendering or OCR."""
    from . import config, pipeline, freight_detail

    records=[]
    annexes=[]
    deferred=[]
    warnings=[]
    per_page=[]
    for index in range(min(doc.page_count,max_pages,config.MAX_PROCESS_PAGES)):
        page=doc[index]
        native=page.get_text("text").strip()
        role=fields.classify(native)
        if config.SPATIAL_ENABLED:
            role=spatial.classify_aliases(native,role)
        if config.SPATIAL_ENABLED and role=="unknown" and len(native)>=80:
            annex=freight_detail.read_page(page,native)
            if annex is not None:
                annexes.append({"page":index+1,"data":annex})
                continue
        if role!="invoice" or len(native)<80:
            deferred.append(index+1)
            continue
        detail={"page":index+1}
        data=pipeline.invoice_data(page,native,"",True,detail,warnings)
        if config.SPATIAL_ENABLED and (not data.get("lr_number") or not data.get("lr_date")):
            annex=freight_detail.read_page(page,native)
            if annex is not None:
                annexes.append({"page":index+1,"data":annex})
        records.append({"page":index+1,"data":data,"detail":detail})
        per_page.append({"page":index+1,
                         "filled_fields": sorted(k for k in spatial.CORE if data.get(k) is not None),
                         "conflicting_fields": sorted(set(detail.get("conflicting_fields",[]))),
                         "amount_basis": data.get("amount_basis")})
    invoice,pages=pipeline.merge_invoices(records,warnings)
    invoice=freight_detail.link_invoice(invoice,annexes,warnings)
    return {"freight_detail_pages":[r["page"] for r in annexes],
            "freight_detail_status":invoice.get("freight_detail_evidence",{}).get("status"),
            "native_invoice_pages":pages,"non_native_invoice_pages":deferred,
            "filled_fields":sorted(k for k in spatial.CORE if invoice.get(k) is not None),
            "gstin_found_count":len(invoice.get("gstins_found") or []),
            "conflicting_fields":sorted(set(invoice.get("conflicting_fields",[]))),
            "amount_basis":invoice.get("amount_basis"),
            "per_page":per_page,"warning_count":len(warnings),
            "scope":"native invoice extraction only; no LR, stamp, signature, or approval checks"}


def run(folder, output, max_pages=4, summary_only=False, pipeline_native=False):
    folder = Path(folder)
    output = Path(output)
    if output.exists():
        raise ValueError("Output already exists; use a new file")
    paths = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    if not paths:
        raise ValueError("No PDFs found")
    documents = []
    for i,path in enumerate(paths,1):
        item = {"document": f"{i:03d}", "pages": []}
        try:
            with pymupdf.open(path) as doc:
                item["page_count"] = doc.page_count
                for j in range(min(doc.page_count,max_pages)):
                    item["pages"].append(inspect_page(doc[j], j+1, summary_only))
                if pipeline_native:
                    item["native_invoice_pipeline"]=native_invoice_report(doc,max_pages)
        except Exception as exc:
            item["error_type"] = type(exc).__name__
        documents.append(item)
    output.write_text(json.dumps({"format": "redacted_native_layout_v2", "summary_only": summary_only, "documents": documents},
                                 indent=2), encoding="utf-8")
    print(f"Redacted native layout written for {len(documents)} PDFs. Review locally before sharing.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-pages", type=int, default=4)
    parser.add_argument("--summary-only", action="store_true", help="Omit layout rows; report field names and method codes only")
    parser.add_argument("--pipeline-native",action="store_true",help="Also run the production native invoice branch, without OCR")
    args = parser.parse_args()
    if not 1 <= args.max_pages <= 4:
        parser.error("--max-pages must be between 1 and 4")
    run(args.input_dir, args.output, args.max_pages, args.summary_only, args.pipeline_native)


if __name__ == "__main__":
    main()
