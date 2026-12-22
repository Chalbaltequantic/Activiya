"""Fail-closed, local-only release check against human-verified invoice values."""
import argparse
import json
from pathlib import Path

from .ground_truth import compare
from .pipeline import FALLBACK_AMOUNT_BASES

REQUIRED = ("invoice_number", "po_number", "lr_number", "independent_lr", "amount")


def verify(expected, directory):
    directory = Path(directory)
    summary_path = directory / "summary.json"
    report = compare(expected, summary_path)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    failures = []
    for item in report["documents"]:
        number = item["document"]
        reasons = [field + ": " + item["fields"][field] for field in REQUIRED
                   if item["fields"][field] != "match"]
        if number is not None:
            observed = summary[int(number)-1]
            path = directory / (number + "_result.json")
            if path.is_file():
                full = json.loads(path.read_text(encoding="utf-8"))
                invoice = full.get("invoice") or {}
                if any(invoice.get(field) != observed.get("invoice", {}).get(field)
                       for field in REQUIRED if field != "independent_lr"):
                    reasons.append("summary and full result disagree")
                if (full.get("lr") or {}).get("lr_number") != observed.get("independent_lr"):
                    reasons.append("summary and full LR result disagree")
                if invoice.get("amount_basis") not in FALLBACK_AMOUNT_BASES:
                    reasons.append("taxable amount basis unconfirmed")
                if set(invoice.get("conflicting_fields") or []) & set(REQUIRED):
                    reasons.append("mandatory field conflict")
                if observed.get("lr_exact_match") is not True or full.get("lr_number_match", {}).get("exact_match") is not True:
                    reasons.append("invoice/LR exact agreement missing")
                if full.get("success") is not True:
                    reasons.append("extraction unsuccessful")
            else:
                reasons.append("full extraction result missing")
        if reasons:
            failures.append({"document": number, "reasons": reasons})
    if report["unlabelled_result_documents"]:
        failures.append({"document": None, "reasons": ["Some processed documents have no verified reference row"]})
    return {"release_ready": not failures, "documents": report["expected_documents"],
            "failures": failures, "scope": "mandatory extraction regression only; not invoice approval"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--results", required=True)
    args = parser.parse_args()
    report = verify(args.expected, args.results)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["release_ready"] else 1)


if __name__ == "__main__":
    main()
