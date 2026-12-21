import unittest
from unittest.mock import patch

from agentic_validation import fields, pipeline
from agentic_validation.lr_layout import candidate
import test_dynamic_pages
from test_dynamic_pages import lines

COVER = [
    "Tax Invoice", "Invoice: INV-ABC123", "Customer PO: 5000012345 | PO Date:",
    "Invoice Date: 15-12-2026", "Total Amount (INR):", "12345.00",
    "Taxable Amount (INR):", "12345.00", "Grand Total (INR):", "14567.10",
    "GSTIN: 27BBBBB0000B1Z0",
]
CONTINUATION = [
    "Page 2 / 2 - Invoice No: INV-ABC123", "CN No", "CN Date &", "(Delivery Date)",
    "Origin", "Destination", "Qty", "Act Wt", "Consignor / Consignee", "Particulars",
    "Qty", "UoM", "Rate", "Amount", "1234567", "08-12-2026", "(09-12-2026)",
    "Test Origin", "Test Destination", "Freight Charge", "12345.00",
]
EMAIL = [
    "From: sender@example.test", "Subject: RFQ : Test lane", "To: receiver@example.test",
    "okay", "Thanks", "From: receiver@example.test", "Subject: rate extension",
    "Requesting rate extension until end of year.", "Quoted LR 1234567 delivered.",
]
FOOTER = [
    "Disclaimer: The information contained in this electronic message or in any trailing messages",
    "is confidential and intended only for the designated recipient. Do not share.",
]


class ContinuationTests(unittest.TestCase):
    def test_label_variants_and_taxable_not_gross(self):
        result = fields.invoice_fields("\n".join(COVER).replace("(INR)", "(₹)"))
        self.assertEqual(result["invoice_number"], "INV-ABC123")
        self.assertEqual(result["po_number"], "5000012345")
        self.assertEqual(result["amount"], "12345.00")
        self.assertEqual(result["gross_amount"], "14567.10")

    def test_invoice_continuation_is_not_lr(self):
        text = "\n".join(CONTINUATION)
        self.assertEqual(fields.classify(text), "invoice")
        self.assertEqual(fields.invoice_fields(text)["lr_number"], "1234567")

    def test_multiple_cn_rows_ambiguous(self):
        text = "\n".join(CONTINUATION + ["7654321", "08-12-2026"])
        self.assertIsNone(fields.invoice_fields(text)["lr_number"])

    def test_conflicting_invoice_labels(self):
        result = fields.invoice_fields("\n".join(COVER + ["Bill No.: INV-OTHER", "Bill No.: INV-THIRD"]))
        self.assertIsNone(result["invoice_number"])

    def test_rate_email_is_not_delivery_confirmation(self):
        result = fields.email_fields("\n".join(EMAIL))
        self.assertEqual(result["sender"], "sender@example.test")
        self.assertEqual(result["email_purpose"], "rate_approval_candidate")
        self.assertEqual(result["approval_lines"], [])
        self.assertNotIn("1234567", result["reference_text"])
        self.assertEqual(fields.classify("\n".join(FOOTER)), "email_continuation")

    def test_quoted_delivery_is_not_top_message(self):
        result = fields.email_fields("From: sender@example.test\nSubject: Update\nokay\nFrom: receiver@example.test\nLR 1234567 delivered.")
        self.assertEqual(result["approval_lines"], [])
        self.assertNotIn("delivered", result["reference_text"])

    def test_five_pages_native_fastpath_and_lr_crop(self):
        fixture = test_dynamic_pages.DynamicPagesTests()
        fixture.setUp()
        try:
            lr = lines("Consignment Note", "Consignment Note No.: 1234567")
            with patch.object(pipeline.config, "MAX_PROCESS_PAGES", 5):
                result = fixture.extract([COVER, CONTINUATION, [], EMAIL, FOOTER],
                                         {3: {"initial": lr, "serial crop": lr}})
            self.assertEqual(result["invoice_pages"], [1, 2])
            self.assertEqual(result["lr_pages"], [3])
            self.assertEqual(result["approval_pages"], [4])
            self.assertEqual(result["email_continuation_pages"], [5])
            self.assertEqual(result["unknown_pages"], [])
            self.assertTrue(result["lr_number_match"]["exact_match"])
            self.assertEqual(result["invoice"]["lr_number"], "1234567")
            self.assertEqual(result["invoice"]["amount"], "12345.00")
            self.assertEqual(result["lr"]["serial_number_evidence"]["retry_method"], "targeted_serial_crop")
            self.assertEqual(result["confirmation_email"]["approval_lines"], [])
            self.assertEqual(result["page_details"]["combined_file"][4]["ocr_method"], "native_pdf")
        finally:
            fixture.doCleanups()

    def test_generic_crop_unreadable_fallback(self):
        fixture = test_dynamic_pages.DynamicPagesTests()
        fixture.setUp()
        try:
            lr = lines("Consignment Note", "CN No.: 1234567")
            result = fixture.extract([COVER, CONTINUATION, []],
                                     {3: {"initial": lr, "serial crop": [], "LR contrast": lr}})
            self.assertTrue(result["lr_number_match"]["exact_match"])
            self.assertEqual(result["lr"]["serial_number_evidence"]["retry_method"], "full_page_contrast_after_crop")
        finally:
            fixture.doCleanups()


if __name__ == "__main__":
    unittest.main()
