import unittest
from unittest.mock import patch

from agentic_validation import fields, pipeline
from agentic_validation.local_evidence import text_evidence, receiving_candidate_hint
from agentic_validation.layout import extract_layout
import test_dynamic_pages
from test_dynamic_pages import INVOICE, LR
import test_pipeline


def box(text, score=.98, x=20, y=20):
    return {"text": text, "score": score,
            "polygon": [[x, y], [x+100, y], [x+100, y+30], [x, y+30]]}


class ResponseCompletenessTests(unittest.TestCase):
    def test_gstin_explicit_roles(self):
        data = fields.invoice_fields("Tax Invoice\nSupplier GSTIN: 07AAAAA0000A1Z0\nBuyer GST No.: 27BBBBB0000B1Z0")
        self.assertEqual(data["vendor_gstin"], "07AAAAA0000A1Z0")
        self.assertEqual(data["customer_gstin"], "27BBBBB0000B1Z0")
        self.assertEqual(data["gstin_role_status"], "explicit_labels")

    def test_gstin_section_candidates_only(self):
        data = fields.invoice_fields("Tax Invoice\nGST No.\n07AAAAA0000A1Z0\nParty Name: Example Customer\nGST No.\n27BBBBB0000B1Z0")
        self.assertIsNone(data["vendor_gstin"])
        self.assertIsNone(data["customer_gstin"])
        self.assertEqual(data["vendor_gstin_candidate"], "07AAAAA0000A1Z0")
        self.assertEqual(data["customer_gstin_candidate"], "27BBBBB0000B1Z0")

    def test_two_gstins_without_roles_not_guessed(self):
        data = fields.invoice_fields("Tax Invoice\n07AAAAA0000A1Z0\n27BBBBB0000B1Z0")
        self.assertIsNone(data["vendor_gstin_candidate"])
        self.assertIsNone(data["customer_gstin_candidate"])

    def test_conflicting_role_labels(self):
        data = fields.invoice_fields("Vendor GSTIN: 07AAAAA0000A1Z0\nSupplier GSTIN: 27BBBBB0000B1Z0")
        self.assertIsNone(data["vendor_gstin"])
        self.assertIn("vendor_gstin", data["conflicting_fields"])

    def test_invoice_table_transport_date(self):
        fixture = test_pipeline.PilotTests()
        fixture.setUp()
        try:
            import pymupdf
            with pymupdf.open(fixture.path) as doc:
                self.assertEqual(extract_layout(doc[0])["lr_date"], "2026-09-13")
        finally:
            fixture.tearDown()

    def test_explicit_date_conflicts(self):
        data = fields.invoice_fields("LR Date: 13/09/26\nCN Date: 15/09/26")
        self.assertIsNone(data["lr_date"])
        self.assertIn("lr_date", data["conflicting_fields"])

    def test_continuation_date(self):
        from test_invoice_continuation import CONTINUATION
        data = fields.invoice_fields("\n".join(CONTINUATION))
        self.assertEqual(data["lr_date"], "2026-12-08")

    def test_text_only_evidence_retained_in_full_response(self):
        fixture = test_dynamic_pages.DynamicPagesTests()
        fixture.setUp()
        try:
            receipt_lines = [box("14/9/26", .978, 20, 30),
                             box("Out -12/91/26", .7953, 30, 70),
                             box("14/9/26", .977, 300, 300)]
            result = fixture.extract([INVOICE, [], []], {2: LR, 3: receipt_lines})
            receipt = result["receiving_document"]
            self.assertEqual(result["supporting_document_type"], "receiving_candidate")
            self.assertEqual(result["candidate_receiving_pages"], [3])
            self.assertEqual(result["confirmed_receiving_pages"], [])
            self.assertTrue(result["lr_number_match"]["exact_match"])
            self.assertEqual(receipt["receiving_date_candidate"], "2026-09-14")
            self.assertEqual(len(receipt["receiving_date_readings"][0]["readings"]), 2)
            self.assertIsNone(receipt["receiving_date"])
            self.assertIsNone(receipt["reference_candidate"])
            self.assertIsNone(receipt["outward_reference_candidate"])
            self.assertEqual(receipt["reference_readings"][0]["reference"], "12/91/26")
            self.assertEqual(receipt["reference_candidate_status"], "unconfirmed")
            self.assertEqual(receipt["stamp_visible"], "not_confirmed")
            self.assertFalse(result["evidence_settings"]["local_visual_analysis_enabled"])
        finally:
            fixture.doCleanups()

    def test_overlapping_dates_not_independent_hint(self):
        evidence = text_evidence([box("14/9/26"), box("14/9/26"), box("Out-1234/26", .8)], .90)
        self.assertFalse(receiving_candidate_hint(evidence))

    def test_unrelated_date_only_not_receiving(self):
        evidence = text_evidence([box("14/9/26"), box("14/9/26", y=200)], .90)
        self.assertFalse(receiving_candidate_hint(evidence))

    def test_visual_failure_retains_text_readings(self):
        fixture = test_pipeline.PilotTests()
        fixture.setUp()
        try:
            lr = [box("Lorry Receipt"), box("LR No.: 1237890")]
            third = [box("14/9/26"), box("Out-1234/26", .79)]
            with patch.object(pipeline.config, "LOCAL_EVIDENCE", True), patch.object(pipeline, "inspect_scan", side_effect=RuntimeError("synthetic")), patch.object(pipeline, "recognize", side_effect=[lr, lr, third]):
                result = pipeline.extract(fixture.path, "receiving")
            self.assertEqual(result["receiving_document"]["receiving_date_candidate"], "2026-09-14")
            self.assertEqual(result["receiving_document"]["visual_evidence_status"], "unavailable")
        finally:
            fixture.tearDown()
