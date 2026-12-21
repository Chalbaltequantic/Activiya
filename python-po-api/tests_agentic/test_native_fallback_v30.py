import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pymupdf
from agentic_validation import pipeline


def record(data, page=1, **kwargs):
    return {"page": page, "data": dict(data), "detail": {
        "ocr_method": "native_pdf", "field_source": "native text",
        "conflicting_fields": [], **kwargs}}


def full():
    return {"invoice_number":"TEST-001", "po_number":"000212",
            "lr_number":"000312", "amount":"13954.00", "invoice_date":"2026-09-26"}


class NativeFallbackTests(unittest.TestCase):
    def setUp(self):
        self.doc = pymupdf.open()
        self.doc.new_page()
        self.doc.new_page()
        self.addCleanup(self.doc.close)

    def run_trial(self, records, values, role="invoice", conflicts=()):
        def invoice_stub(page, native, strong, use_native, detail, warnings):
            detail["retry_ocr_lines"] = []
            detail["conflicting_fields"] = list(conflicts)
            return dict(values)
        with patch.object(pipeline,"timed_ocr",return_value=[]) as ocr, \
                patch.object(pipeline,"classify_scan",return_value=(role, {})), \
                patch.object(pipeline,"invoice_data",side_effect=invoice_stub):
            warnings = []
            pipeline.native_invoice_fallback(self.doc, records, warnings)
        return ocr.call_count, warnings

    def test_complete_and_multi_page_complete_skip(self):
        data = full()
        self.assertEqual(self.run_trial([record(data)], {})[0], 0)
        one = dict(data, lr_number=None)
        two = {"invoice_number":data["invoice_number"],"lr_number":data["lr_number"]}
        self.assertEqual(self.run_trial([record(one),record(two,2)], {})[0], 0)

    def test_fill_missing_fields_without_replacing_existing(self):
        r = record(dict(full(),lr_number=None,amount=None))
        candidate = dict(full(),amount_basis="spatial_taxable_value")
        self.run_trial([r],candidate)
        self.assertEqual(r["data"],candidate)
        self.assertEqual(r["detail"]["native_ocr_fallback"]["status"],"filled")
        self.assertEqual(r["detail"]["native_ocr_fallback"]["filled_fields"],["lr_number","amount"])

    def test_disagreement_blocks_other_fields(self):
        r = record(dict(full(),lr_number=None))
        self.run_trial([r],dict(full(),invoice_number="DIFFERENT"))
        self.assertIsNone(r["data"]["lr_number"])
        self.assertEqual(r["detail"]["native_ocr_fallback"]["status"],"conflicting_readings")

    def test_unsupported_amount_basis_not_used(self):
        r = record(dict(full(),amount=None))
        self.run_trial([r],dict(full(),amount_basis="gross_total"))
        self.assertIsNone(r["data"]["amount"])

    def test_rcm_not_used_when_native_explicitly_non_rcm(self):
        r = record(dict(full(),amount=None,additional_fields={"rcm":False}))
        self.run_trial([r],dict(full(),amount_basis="rcm_freight_column_and_total"))
        self.assertIsNone(r["data"]["amount"])

    def test_prior_conflict_and_ambiguous_merge_skip(self):
        r = record(dict(full(),lr_number=None),conflicting_fields=["lr_number"])
        self.assertEqual(self.run_trial([r],full())[0],0)
        r = record(dict(full(),lr_number=None))
        self.assertEqual(self.run_trial([r,record(dict(full(),invoice_number="OTHER"),2)],full())[0],0)

    def test_non_invoice_ocr_rejected(self):
        r = record(dict(full(),lr_number=None))
        self.run_trial([r],full(),role="lr")
        self.assertIsNone(r["data"]["lr_number"])
        self.assertEqual(r["detail"]["native_ocr_fallback"]["status"],"ocr_page_type_unconfirmed")

    def test_ocr_conflict_rejected(self):
        r = record(dict(full(),lr_number=None))
        self.run_trial([r],full(),conflicts=["lr_number"])
        self.assertIsNone(r["data"]["lr_number"])

    def test_engine_error_is_recoverable(self):
        r = record(dict(full(),lr_number=None))
        with patch.object(pipeline,"timed_ocr",side_effect=RuntimeError("private")):
            pipeline.native_invoice_fallback(self.doc,[r],[])
        self.assertIsNone(r["data"]["lr_number"])
        self.assertEqual(r["detail"]["native_ocr_fallback"]["status"],"unavailable")

    def test_end_to_end_native_missing_lr(self):
        values = ["Tax Invoice","Bill No.: INV-123456","PO No.: 5000088899",
                  "LR No.: 1237890","Taxable Value: 13954.00","GSTIN: 07AAAAA0000A1Z0"]
        lines = [
            {"text":value,"score":.99,
             "polygon":[[30,40+i*30],[300,40+i*30],[300,60+i*30],[30,60+i*30]]}
            for i,value in enumerate(values)
        ]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.pdf"
            with pymupdf.open() as doc:
                page=doc.new_page()
                for i,value in enumerate(v for v in values if not v.startswith("LR No.")):
                    page.insert_text((30,40+i*20),value)
                doc.save(path)
            with patch.object(pipeline.config,"NATIVE_OCR_FALLBACK",True), \
                    patch.object(pipeline.config,"LOCAL_EVIDENCE",False), \
                    patch.object(pipeline,"timed_ocr",return_value=lines) as ocr:
                result=pipeline.extract(path)
            self.assertEqual(ocr.call_count,2)
            self.assertEqual(result["invoice"]["lr_number"],"1237890")
            self.assertEqual(result["invoice"]["amount"],"13954.00")
            self.assertEqual(result["page_details"]["combined_file"][0]["native_ocr_fallback"]["status"],"filled")
            self.assertFalse(result["lr_number_match"]["exact_match"])
            self.assertEqual(result["status"],"review_required")
