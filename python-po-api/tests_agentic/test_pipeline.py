import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from agentic_validation import fields, pipeline
from agentic_validation.api import app
from agentic_validation.layout import extract_layout
from agentic_validation.validation import Expected, validate


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "sample.pdf"
        doc = pymupdf.open()
        page = doc.new_page(width=842, height=595)
        page.insert_text((30, 40), "EXAMPLE TRANSPORT CO")
        page.insert_text((30, 60), "Tax Invoice")
        page.insert_text((30, 80), "Bill No.: 987654321")
        page.insert_text((30, 100), "GST No. 07AAAAA0000A1Z0")
        page.insert_text((30, 120), "Sr.  Date       Gr No.       Inv/PO /Shipment No    Truck No.")
        for x, value in ((30, "1"), (50, "13/09/26"), (120, "1237890"), (180, "50000888"), (290, "XX1AB-1234")):
            page.insert_text((x, 150), value)
        page.insert_text((180, 162), "99")
        page.insert_text((500, 200), "Taxable Value 13,954.00")
        page.insert_text((500, 220), "Total 16,466")
        page = doc.new_page()
        page.insert_text((30, 40), "Lorry Receipt")
        page = doc.new_page()
        page.insert_text((30, 40), "Email screenshot")
        doc.save(self.path)
        doc.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_invoice_layout(self):
        with pymupdf.open(self.path) as doc:
            result = extract_layout(doc[0])
        self.assertEqual(result["amount"], "13954.00")
        self.assertEqual(result["gross_amount"], "16466.00")
        self.assertEqual(result["po_number"], "5000088899")
        self.assertEqual(result["lr_number"], "1237890")

    def test_labels_and_gross(self):
        parsed = fields.invoice_fields("Tax Invoice\nBill No.: TEST-123\nPO No.: 5000088899\nLR No.: 1237890\nTotal Amount: 16466")
        self.assertEqual(parsed["invoice_number"], "TEST-123")
        self.assertIsNone(parsed["amount"])
        self.assertEqual(parsed["gross_amount"], "16466.00")

    def test_conflict_not_resolved(self):
        self.assertIsNone(fields.lr_fields("LR No.: 123456\nLR No.: 999999")["lr_number"])
        self.assertIsNone(fields.amount_value("NaN"))

    def test_three_pages_and_strict_validation(self):
        def lines(*values):
            return [{"text": x, "score": 0.99, "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]]} for x in values]
        lr_ocr = lines("Lorry Receipt", "LR No.: 1237890")
        email_ocr = lines("From: approved@example.test", "Subject: Delivery", "LR 1237890 delivered and confirmed.")
        with patch.object(pipeline, "recognize", side_effect=[lr_ocr, lr_ocr, email_ocr]), patch.object(pipeline.config, "VISION", False):
            result = pipeline.extract(self.path)
        self.assertEqual(result["invoice"]["invoice_number"], "987654321")
        self.assertEqual(result["lr"]["lr_number"], "1237890")
        self.assertEqual(result["confirmation_email"]["sender"], "approved@example.test")
        self.assertEqual(len(result["page_details"]["combined_file"]), 3)
        self.assertTrue(result["lr_number_match"]["exact_match"])
        expected = Expected(invoice_number="987654321", po_number="5000088899", lr_number="1237890",
                            freight_amount="13954.00", confirmation_sender="approved@example.test")
        self.assertEqual(validate(result, expected)["status"], "invalid")  # no actual sign/stamp
        result["checks"].update(invoice_signature="present", lr_stamp="present", lr_signature="present")
        decision = validate(result, expected)
        self.assertEqual(decision["candidate_status"], "valid")
        self.assertFalse(decision["approval_allowed"])
        result["confirmation_email"]["negative_or_conditional"] = True
        self.assertEqual(validate(result, expected)["status"], "invalid")
        wrong = expected.model_copy(update={"lr_number": "01237890"})
        self.assertEqual(validate(result, wrong)["status"], "invalid")

    def test_single_unrecognized_page_is_review_required(self):
        path = Path(self.tmp.name) / "wrong.pdf"
        doc = pymupdf.open()
        doc.new_page()
        doc.save(path)
        doc.close()
        with patch.object(pipeline, "recognize", return_value=[]):
            result = pipeline.extract(path)
        self.assertFalse(result["success"])
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["unknown_pages"], [1])

    def test_swagger_and_auth(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertIn("/api/agentic-freight/extract", client.get("/openapi.json").json()["paths"])
            with patch("agentic_validation.config.API_KEY", "test-key"):
                self.assertEqual(client.post("/api/agentic-freight/extract", files={"invoice": ("x.pdf", b"test")}).status_code, 401)
                self.assertEqual(client.post("/api/agentic-freight/extract", headers={"X-API-Key": "test-key"}, files={"invoice": ("x.txt", b"test")}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
