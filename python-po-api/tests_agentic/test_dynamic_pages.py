import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from agentic_validation import pipeline
from agentic_validation.validation import Expected, validate
from agentic_validation.lr_layout import candidate


def lines(*values):
    return [
        {"text": value, "score": .99, "polygon": [[0, 0], [100, 0], [100, 30], [0, 30]]}
        for value in values
    ]


INVOICE = [
    "Tax Invoice", "Bill No.: INV-123456", "PO No.: 5000088899",
    "LR No.: 1237890", "Taxable Value: 13954.00", "GSTIN: 07AAAAA0000A1Z0",
]
LR = lines("Lorry Receipt", "LR No.: 1237890")
RECEIVING = lines("Goods Received", "LR No.: 1237890", "Received by: Test Receiver")
EMAIL = lines("From: approved@example.test", "Subject: Delivery", "LR 1237890 delivered and confirmed.")


class DynamicPagesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "sample.pdf"

    def extract(self, pages, scans, supporting="auto"):
        with pymupdf.open() as doc:
            for content in pages:
                p = doc.new_page()
                for i, text in enumerate(content):
                    p.insert_text((30, 40 + i*20), text)
            doc.save(self.path)

        def fake_ocr(image, page, phase):
            if page not in scans:
                self.fail(f"Unexpected OCR call on page {page}, {phase}")
            value = scans[page]
            return value[phase] if isinstance(value, dict) else value

        with patch.object(pipeline.config, "LOCAL_EVIDENCE", False), patch.object(pipeline, "timed_ocr", side_effect=fake_ocr):
            return pipeline.extract(self.path, supporting)

    def test_one_invoice_no_lr(self):
        result = self.extract([INVOICE], {})
        self.assertTrue(result["success"])
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["invoice_pages"], [1])
        self.assertEqual(result["lr_pages"], [])
        self.assertFalse(result["lr_number_match"]["exact_match"])

    def test_two_pages_with_missing_support(self):
        result = self.extract([INVOICE, []], {2: LR}, "receiving")
        self.assertTrue(result["success"])
        self.assertEqual(result["page_count"], 2)
        self.assertEqual(result["invoice_pages"], [1])
        self.assertEqual(result["lr_pages"], [2])
        self.assertTrue(result["lr_number_match"]["exact_match"])
        self.assertEqual(result["supporting_document_type"], "missing")
        self.assertTrue(any("Required supporting document" in w for w in result["warnings"]))

    def test_four_pages_reordered_and_extra_page(self):
        result = self.extract([[], [], INVOICE, []], {1: RECEIVING, 2: [], 4: LR}, "receiving")
        self.assertEqual(result["page_count"], 4)
        self.assertEqual(result["invoice_pages"], [3])
        self.assertEqual(result["lr_pages"], [4])
        self.assertEqual(result["receiving_pages"], [1])
        self.assertEqual(result["unknown_pages"], [2])
        self.assertEqual(result["receiving_document"]["source_page"], 1)
        self.assertTrue(result["lr_number_match"]["exact_match"])
        self.assertEqual(result["lr_number_match"]["lr_serial_number"], "1237890")
        self.assertEqual(result["lr_number_match"]["lr_source_pages"], [4])
        self.assertIsNone(result["lr_number_match"]["page_2_serial_number"])

    def test_six_pages_different_types(self):
        with patch.object(pipeline.config, "MAX_PROCESS_PAGES", 6):
            result = self.extract([[], [], INVOICE, [], [], []],
                                  {1: EMAIL, 2: LR, 4: [], 5: RECEIVING, 6: lines("packing list")}, "receiving")
        self.assertEqual(result["approval_pages"], [1])
        self.assertEqual(result["receiving_pages"], [5])
        self.assertEqual(result["unknown_pages"], [4, 6])
        self.assertEqual(result["supporting_document_type"], "receiving")
        self.assertEqual(len(result["page_details"]["combined_file"]), 6)

    def test_multiple_different_invoices_not_merged(self):
        second = [v.replace("INV-123456", "INV-999999") for v in INVOICE]
        result = self.extract([INVOICE, second, []], {3: LR})
        self.assertEqual(result["invoice_pages"], [1, 2])
        self.assertFalse(result["success"])
        self.assertEqual(result["invoice"], {})
        self.assertFalse(result["lr_number_match"]["exact_match"])

    def test_same_invoice_pages_can_supply_complementary_fields(self):
        first = [v for v in INVOICE if "Taxable Value:" not in v]
        second = ["Tax Invoice", "Bill No.: INV-123456", "Taxable Value: 13954.00", "Freight transport charges for the invoice shown above"]
        result = self.extract([first, second, []], {3: LR})
        self.assertTrue(result["success"])
        self.assertEqual(result["invoice"]["source_pages"], [1, 2])
        self.assertEqual(result["invoice"]["amount"], "13954.00")
        self.assertTrue(result["lr_number_match"]["exact_match"])

    def test_same_invoice_number_conflicting_amounts_not_selected(self):
        second = [v.replace("13954.00", "999.00") for v in INVOICE]
        result = self.extract([INVOICE, second, []], {3: LR})
        self.assertIsNone(result["invoice"]["amount"])
        self.assertTrue(any("Conflicting invoice amount" in w for w in result["warnings"]))

    def test_multiple_lr_conflict(self):
        result = self.extract([INVOICE, [], []], {2: LR, 3: lines("Lorry Receipt", "LR No.: 9876543")})
        self.assertEqual(result["lr_pages"], [2, 3])
        self.assertEqual(result["lr"], {})
        self.assertFalse(result["lr_number_match"]["exact_match"])

    def test_transport_form_geometry_detected_without_page_hint(self):
        def box(text, x, y, w, h, score=.98):
            return {"text": text, "score": score, "polygon": [[x,y], [x+w,y], [x+w,y+h], [x,y+h]]}
        first = [
            box("EXAMPLE TRANSPORT CO", 400, 40, 800, 50),
            box("= N.No.:", 70, 180, 150, 45, .76),
            box("1237890", 310, 175, 220, 60, .95),
            box("F.M.No.:", 650, 200, 120, 35),
            box("Description (Said To Contain)", 400, 600, 400, 35),
        ]
        result = self.extract([[], INVOICE], {1: {"initial": first, "serial crop": lines("1237890")}})
        self.assertEqual(result["lr_pages"], [1])
        self.assertEqual(result["invoice_pages"], [2])
        self.assertTrue(result["lr_number_match"]["exact_match"])

    def test_signature_checked_only_on_real_invoice(self):
        with patch.object(pipeline, "inspect_pdf_signature", return_value={"signature_present": True}) as inspect:
            result = self.extract([[], INVOICE, []], {1: LR, 3: EMAIL})
        inspect.assert_called_once_with(self.path, [2])
        self.assertEqual(result["checks"]["invoice_signature"], "present")

    def test_duplicate_conflicting_support_not_merged(self):
        result = self.extract([INVOICE, [], [], []], {2: LR, 3: EMAIL, 4: lines("From: other@example.test", "Subject: Delivery", "LR 1237890 not approved")})
        self.assertEqual(result["approval_pages"], [3, 4])
        self.assertEqual(result["confirmation_email"], {})
        expected = Expected(invoice_number="INV-123456", po_number="5000088899", lr_number="1237890",
                            freight_amount="13954.00", confirmation_sender="approved@example.test")
        decision = validate(result, expected)
        self.assertFalse(decision["approval_allowed"])
        self.assertEqual(decision["status"], "invalid")

    def test_configurable_safety_limit(self):
        with patch.object(pipeline.config, "MAX_PAGES", 2):
            with self.assertRaisesRegex(pipeline.DocumentError, "1 to 2 pages"):
                self.extract([INVOICE, [], []], {2: LR, 3: RECEIVING})


if __name__ == "__main__":
    unittest.main()
