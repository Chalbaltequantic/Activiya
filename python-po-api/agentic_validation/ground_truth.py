"""Private exact-match benchmark. This does not authorize any invoice."""
import argparse
from collections import Counter
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path

IDENTIFIERS = ("invoice_number","po_number","lr_number","independent_lr")
MONEY = ("amount","gross_amount")
FLAGS = ("gst_present","invoice_signature","invoice_stamp","lr_signature","lr_stamp")
FIELDS = ("invoice_number","invoice_date","po_number","lr_number","independent_lr","amount","gross_amount",*FLAGS)
MISSING = (None,"")
ABSENT = "absent"


def create_template(folder, output):
    paths=sorted((p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower()==".pdf"),
                 key=lambda p:(p.name.casefold(),p.name))
    if not paths:
        raise ValueError("No PDFs found")
    with Path(output).open("x",encoding="utf-8-sig",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=("file",*FIELDS))
        writer.writeheader()
        for path in paths:
            writer.writerow({"file":path.name})


def expected_value(field,value):
    value=value.strip()
    if not value:
        return None
    if value.casefold()==ABSENT:
        return ABSENT
    if field in FLAGS:
        if value.casefold() not in ("yes","no"):
            raise ValueError(f"Expected yes/no/blank for {field}")
        return value.casefold()
    if field=="invoice_date":
        return date.fromisoformat(value).isoformat()
    if field in MONEY:
        number=Decimal(value.replace(",",""))
        if not number.is_finite() or number<0 or number!=number.quantize(Decimal(".01")):
            raise ValueError(f"Invalid decimal for {field}")
        return number
    return value


def observed_value(field,item):
    invoice=item.get("invoice",{})
    if field=="gst_present":
        return "yes" if invoice.get("gstins_found") else None
    if field in FLAGS:
        state=item.get("checks",{}).get(field)
        return {"present":"yes","absent":"no"}.get(state)
    value=item.get("independent_lr") if field=="independent_lr" else invoice.get(field)
    if value in MISSING:
        return None
    if field in MONEY:
        try:
            number=Decimal(str(value).replace(",",""))
            return number if number.is_finite() else None
        except InvalidOperation:
            return None
    return str(value).strip()


def compare(expected_csv, summary_json):
    with Path(expected_csv).open(encoding="utf-8-sig",newline="") as handle:
        reader=csv.DictReader(handle)
        if not set(("file",*FIELDS))<=set(reader.fieldnames or []):
            raise ValueError("Expected CSV columns do not match the generated template")
        rows=list(reader)
    if not rows:
        raise ValueError("Expected CSV is empty")
    actual=json.loads(Path(summary_json).read_text(encoding="utf-8"))
    by_name={}
    for i,item in enumerate(actual,1):
        name=item["file"].casefold()
        if name in by_name:
            raise ValueError("Duplicate result filename")
        by_name[name]=(i,item)
    seen=set()
    output=[]
    counts={field:Counter() for field in FIELDS}
    for row in rows:
        name=row["file"].strip().casefold()
        if not name or name in seen:
            raise ValueError("Missing or duplicate expected filename")
        seen.add(name)
        found=by_name.get(name)
        statuses={}
        for field in FIELDS:
            truth=expected_value(field,row[field] or "")
            if truth is None:
                status="unlabelled"
            elif found is None or found[1].get("success") is False:
                status="not_processed"
            else:
                read=observed_value(field,found[1])
                if truth == ABSENT:
                    # No extraction does NOT establish actual absence.
                    status="unexpected_value" if read is not None else "not_extracted_expected_absent"
                elif read is None:
                    status="unconfirmed" if field in FLAGS else "missing"
                else:
                    status="match" if read==truth else "mismatch"
            statuses[field]=status
            counts[field][status]+=1
        output.append({"document":f"{found[0]:03d}" if found else None,"fields":statuses})
    return {"scope":"local ground truth comparison; not business approval",
            "expected_documents":len(rows),"processed_documents":len(actual),
            "unlabelled_result_documents":len(set(by_name)-seen),
            "counts":{k:dict(v) for k,v in counts.items()},"documents":output}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected",required=True,help="Private CSV (keep identifiers as Text in Excel)")
    parser.add_argument("--input-dir",help="Create an empty template for PDF filenames")
    parser.add_argument("--summary",help="Private batch summary.json to compare")
    parser.add_argument("--output",help="Redacted accuracy report path")
    args=parser.parse_args()
    if args.input_dir and not args.summary and not args.output:
        create_template(args.input_dir,args.expected)
        print("Private blank ground-truth template created.")
    elif args.summary and args.output and not args.input_dir:
        report=compare(args.expected,args.summary)
        with Path(args.output).open("x",encoding="utf-8") as handle:
            json.dump(report,handle,indent=2)
        print("Redacted comparison written; review it locally before sharing.")
    else:
        parser.error("Use --input-dir to create template OR --summary with --output to compare")


if __name__=="__main__":
    main()
